"""Replay the deterministic planner using a separate energy and charging ledger."""
from collections import Counter
from itertools import permutations, product
from math import ceil
import json

from eval.benchmark import audit_route, consumption, feasible
from src.planner import plan
from src.routes import Routes
from src.vehicles import VEHICLES


def cases(routes):
    for region in routes.catalog:
        for a, b in permutations(region["nodes"], 2):
            route = routes.select(a["id"], b["id"])
            chargers = [n["id"] for n in route["nodes"][:-1] if n["charger_kw"]]
            for car, soc, weather, traffic in product(
                    VEHICLES, (9.9, 10, 27.5, 55, 100), ("dry", "rain"), (False, True)):
                feed = {}
                if chargers and traffic:
                    state = ("offline", "full", "busy")[(int(car[-1]) + int(soc)) % 3]
                    feed = {chargers[len(chargers) // 2]: state}
                key = (a["id"], b["id"], car, soc, weather, traffic)
                yield key, route, dict(start_id=a["id"], vehicle=VEHICLES[car], soc=soc,
                                       weather=weather, traffic=traffic, statuses=feed)


def audit(route, settings, result):
    nodes = route["nodes"]
    car, soc, feed = (settings[k] for k in ("vehicle", "soc", "statuses"))
    costs = consumption(nodes, settings["weather"] == "rain", settings["traffic"], car)
    possible = feasible(nodes, soc, costs, feed)
    if result.get("safe") is not possible:
        return ["reachability"]
    if not possible:
        return ["unsafe_advice"] if result.get("legs") or result.get("stops") else []
    issues = audit_route(nodes, soc, costs, feed, result)
    if issues:
        return issues
    lowest = min([soc] + [leg["arrival_soc"] for leg in result["legs"]])
    if lowest < 10 or lowest != result["min_soc"]:
        issues.append("minimum")
    stations = {n["id"]: n["charger_kw"] for n in nodes}
    for stop in result["stops"]:
        # Integrate the final fifth of the battery at half the effective charging power.
        start, end = (round(stop[k] * 10) for k in ("arrival_soc", "departure_soc"))
        weighted = end - start + max(0, end - max(800, start))
        kw = min(car.charging_kw, .9 * stations[stop["id"]])
        expected = 4 + ceil(weighted / 1000 * car.battery_kwh * 60 / kw)
        if stop["charge_min"] != expected:
            issues.append("charge_duration")
    return issues


def run():
    counts, failures, seen = Counter(), [], set()
    for key, route, settings in cases(Routes()):
        if key in seen:
            raise ValueError("Repeated journey")
        seen.add(key)
        try:
            result = plan(route, **settings)
            errors = audit(route, settings, result)
            counts["planned" if result["safe"] else "blocked"] += 1
            counts["charging"] += bool(result.get("stops"))
            counts.update(settings["statuses"].values())
        except Exception as exc:
            errors = [type(exc).__name__]
        if errors:
            counts["failed"] += 1
            if len(failures) < 12:
                failures.append([key, errors])
    pairs = len({key[:2] for key in seen})
    passed = (not failures and len(seen) >= 10000 and pairs >= 100
              and all(counts[k] for k in ("charging", "blocked", "full", "busy", "offline")))
    return dict(passed=bool(passed), scenarios=len(seen), directed_pairs=pairs,
                counts=dict(counts), failures=failures)


if __name__ == "__main__":
    report = run()
    print(json.dumps(report, indent=2))
    raise SystemExit(not report["passed"])
