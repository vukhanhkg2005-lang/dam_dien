"""Audit highway forecasts against a separate energy ledger on every selectable route."""
import itertools
import json
import math
import sys
import tempfile
from collections import Counter
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from eval.benchmark import audit_route, consumption, feasible
from src.routes import Routes
from src.trips import Trips
from src.vehicles import VEHICLES


def check_case(service, model, body):
    """Recompute reference costs without calling the serving curve or the planner's cost function."""
    car = VEHICLES[body["vehicle_id"]]
    rain, soc = body["weather"] == "rain", body["soc"]
    speed, temp = body["highway_kmh"], body["ambient_c"]
    nodes = service.routes.select(body["origin"], body["destination"])["nodes"]
    km = sum(n["highway_km"] for n in nodes)
    w, cold, heat = model["weights"]
    predicted = (model["intercept"] + w * speed**2 / 10000
                 + cold * max(0, 20-temp)/10 + heat * max(0, temp-25)/10)
    ratio = predicted / (model["intercept"] + w)
    rate = car.highway_kwh_100km * ratio
    budget = replace(car, highway_kwh_100km=max(car.highway_kwh_100km, rate))
    costs = consumption(nodes, rain, False, budget)
    base = consumption(nodes, rain, False, car)
    preview = service.preview(body)
    trip = service.create("energy-audit", body)
    forecast = trip.get("highway")
    errors = []
    if bool(forecast) != bool(km) or preview["highway"] != forecast:
        errors.append("forecast_presence")
    if forecast:
        kwh = rate * km / 100 * (1.16 if rain else 1)
        if (not math.isclose(forecast["multiplier"], ratio)
                or abs(forecast["kwh"] - kwh) > .005001
                or abs(forecast["battery_pct"] - 100*kwh/car.battery_kwh) > .050001):
            errors.append("forecast_value")
    actual = consumption(nodes, rain, False, service.vehicle_for(trip))
    if actual != costs or any(new < old for new, old in zip(actual, base)):
        errors.append("budget")
    if any(a != b and not n["highway_km"] for a, b, n in zip(actual, base, nodes[1:])):
        errors.append("city_segment_changed")
    possible = feasible(nodes, soc, costs, {})
    candidate = trip["active"]
    if possible != bool(candidate) or trip["state"] != ("active" if possible else "blocked"):
        errors.append("reachability")
    if candidate:
        errors.extend(audit_route(nodes, soc, costs, {}, candidate))
    return errors, bool(km), bool(candidate), costs != base


def run():
    model = json.loads((ROOT / "models/highway.json").read_text(encoding="utf-8"))
    routes = Routes()
    pairs = [(a["id"], b["id"]) for region in routes.catalog
             for a, b in itertools.permutations(region["nodes"], 2)]
    if len(set(pairs)) != len(pairs) or len(pairs) < 100 or len(VEHICLES) < 6:
        raise ValueError("Incomplete route / vehicle catalog")
    counts, errors = Counter(), []
    (ROOT / ".local").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / ".local") as tmp:
        service = Trips(Path(tmp) / "audit.sqlite3", routes)
        for (origin, destination), car in itertools.product(pairs, VEHICLES):
            for speed, temp, weather, soc in ((80, 25, "dry", 58), (100 if car == "vf3" else 120, 10, "rain", 25)):
                body = dict(origin=origin, destination=destination, vehicle_id=car, soc=soc,
                            weather=weather, highway_kmh=speed, ambient_c=temp)
                issues, highway, active, increased = check_case(service, model, body)
                counts["cases"] += 1
                counts["with_highway"] += highway
                counts["higher_budget"] += increased
                counts["planned" if active else "blocked"] += 1
                if issues:
                    errors.append(dict(case=body, errors=issues))
    if not (0 < counts["higher_budget"] < counts["with_highway"] < counts["cases"]
            and counts["planned"] and counts["blocked"]):
        raise ValueError("Missing coverage of budget, road type or blocked trips")
    return dict(pairs=len(pairs), vehicles=len(VEHICLES), counts=dict(counts), failures=errors)


if __name__ == "__main__":
    report = run()
    print(json.dumps(report, indent=2))
    sys.exit(bool(report["failures"]))
