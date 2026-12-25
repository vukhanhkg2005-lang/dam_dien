"""Paired schedule stress audit. No real-world incident probabilities are inferred."""
import argparse
import itertools
import json
import math
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from eval.benchmark import audit_route, feasible
from src import risk
from src.planner import plan
from src.routes import Routes
from src.vehicles import VEHICLES


def independent_costs(nodes, car, rain, bp):
    # Reconstruct each segment from map measurements, not from planned arrival SOC.
    costs = []
    for start, end in zip(nodes, nodes[1:]):
        km = end["km"] - start["km"]
        highway = min(km, max(0, end["highway_km"]))
        drive = ((km - highway) * car.consumption_kwh_100km + highway * car.highway_kwh_100km) / 100
        climb = end["ascent_m"] * car.loaded_kg * 9.81 / (3_600_000 * .85)
        cost = (drive * (1.16 if rain else 1) + climb) * (bp / 10000)
        costs.append(math.ceil(cost / car.battery_kwh * 1000))
    return costs


def actual_departure(arrival, minutes, station, car):
    # Invert the charging curve analytically in weighted tenths of a percent.
    power = min(.9 * station["charger_kw"], car.charging_kw)
    capacity = math.floor((minutes - 4) * power * 1000 / (60 * car.battery_kwh) + 1e-10)
    low = min(capacity, max(0, 800 - arrival))
    return min(1000, arrival + low + (capacity - low) // 2)


def breach(nodes, car, start, candidate, costs, extra_minutes=0):
    dwell = {s["id"]: s["charge_min"] + extra_minutes for s in candidate["stops"]}
    battery = start * 10
    charged = False
    for station, demand in zip(nodes, costs):
        if station["id"] in dwell:
            battery = actual_departure(battery, dwell[station["id"]], station, car)
            charged = True
        battery -= demand
        if battery < 100:
            return "after_charge" if charged else "before_charge"
    return "passed"


def run():
    catalog = Routes()
    scores = risk.load_scores()
    calibration = json.loads(risk.REPORT.read_text(encoding="utf-8"))
    budgets = {"fast": 10800, "balanced": calibration["p80_bp"], "cautious": calibration["p95_bp"]}
    budgets = {mode: max(10800, bp) for mode, bp in budgets.items()}
    if any(risk.margin(risk.policy(mode, scores)) != bp for mode, bp in budgets.items()):
        raise ValueError("Calibration / strategy mismatch")
    pairs = [(o["id"], d["id"]) for region in catalog.catalog
             for o, d in itertools.permutations(region["nodes"], 2)]
    modes = {m: Counter() for m in budgets}
    common = {m: Counter() for m in (*budgets, "fast_plus_5_minutes")}
    failures = []
    total = paired = 0
    for origin, destination in pairs:
        route = catalog.select(origin, destination)
        nodes = route["nodes"]
        for car, weather in itertools.product(VEHICLES.values(), ("dry", "rain")):
            # Same set of shocks for every schedule on this road and vehicle.
            costs = {bp: independent_costs(nodes, car, weather == "rain", bp)
                     for bp in {*scores, *budgets.values(), 11340, 11880}}
            for soc in (25, 43, 58, 82):
                total += 1
                selected = {}
                for mode, bp in budgets.items():
                    current = modes[mode]
                    candidate = plan(route, vehicle=car, weather=weather, soc=soc, start_id=origin, budget_bp=bp)
                    possible = feasible(nodes, soc, costs[bp], {})
                    errors = [] if candidate["safe"] == possible else ["reachability"]
                    if candidate["safe"]:
                        selected[mode] = candidate
                        current["planned"] += 1
                        errors.extend(audit_route(nodes, soc, costs[bp], {}, candidate))
                        if breach(nodes, car, soc, candidate, costs[bp]) != "passed":
                            errors.append("own_budget")
                        expected = Counter(breach(nodes, car, soc, candidate, costs[s]) for s in scores)
                        observed = risk.replay(route, car, soc, weather, False, candidate, scores)
                        for k in ("before_charge", "after_charge"):
                            current[k] += expected[k]
                            if expected[k] != observed[k]:
                                errors.append(k)
                        current["trials"] += len(scores)
                        if observed["breaches"] != len(scores) - expected["passed"] or observed["trials"] != len(scores):
                            errors.append("counts")
                    else:
                        current["blocked"] += 1
                    if errors:
                        failures.append(dict(pair=[origin, destination], car=car.id, weather=weather,
                                             soc=soc, mode=mode, errors=errors))
                # Avoid credit for refusing hard journeys. Compare on common support only.
                if len(selected) != len(budgets) or not selected["fast"]["stops"]:
                    continue
                paired += 1
                fast = selected["fast"]
                for mode, tally in common.items():
                    candidate = selected.get(mode, fast)
                    extra = 5 if mode == "fast_plus_5_minutes" else 0
                    tally["extra_minutes"] += round(candidate["total_min"] - fast["total_min"], 1) + extra * len(candidate["stops"])
                    for tag, bp in (("plus_5", 11340), ("plus_10", 11880)):
                        outcome = breach(nodes, car, soc, candidate, costs[bp], extra)
                        tally[tag] += outcome != "passed"
                        tally[tag + "_before_charge"] += outcome == "before_charge"
                    tally["empirical_breaches"] += sum(
                        breach(nodes, car, soc, candidate, costs[s], extra) != "passed" for s in scores)
    coverage = calibration["interval95_hits"] / calibration["trips"]
    checks = {
        "matrix": len(set(pairs)) >= 100 and total * len(modes) >= 10000 and paired > 0,
        "interval_coverage": .93 <= coverage <= .97,
        "independent_replay": not failures,
        "paired_stress": common["balanced"]["plus_5"] == 0 and common["cautious"]["plus_10"] == 0,
        "paired_empirical_improvement": common["fast"]["empirical_breaches"] >
            common["balanced"]["empirical_breaches"] > common["cautious"]["empirical_breaches"],
        "paired_time_tradeoff": 0 < common["balanced"]["extra_minutes"] < common["cautious"]["extra_minutes"],
    }
    return dict(passed=all(checks.values()), checks=checks, directed_pairs=len(pairs), cases=total,
                strategy_cases=total * len(modes), scenarios=len(scores), interval95_coverage=round(coverage, 5),
                budgets_bp=budgets, by_strategy=modes, paired_charging_cases=paired, paired=common,
                failure_count=len(failures), examples=failures[:5])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    output_args = parser.add_mutually_exclusive_group()
    output_args.add_argument("--json", type=Path)
    output_args.add_argument("--check", action="store_true", help="Compare against the published replay counts")
    args = parser.parse_args()
    report = run()
    output = json.dumps(report, indent=2)
    print(output)
    if args.check and json.loads((ROOT / "eval/risk_results.json").read_text(encoding="utf-8")) != report:
        raise SystemExit("Stress results differ from release")
    if args.json:
        args.json.write_text(output + "\n", encoding="utf-8")
    sys.exit(not report["passed"])
