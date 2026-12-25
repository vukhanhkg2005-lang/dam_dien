"""Fastest allowed charging schedule on one ordered corridor, with conservative energy accounting."""
import math
from dataclasses import dataclass
from .vehicles import REFERENCE

RESERVE = 100  # tenths of one percent
SCALE = 10_000  # energy multipliers in basis points
FLOOR = 10_800


def station_feed(nodes, statuses):
    valid = {"available", "busy", "full", "offline"}
    if not isinstance(statuses, dict) or any(k not in {n["id"] for n in nodes} or v not in valid
                                             for k, v in statuses.items()):
        raise ValueError("invalid station feed")
    return {n["id"]: statuses.get(n["id"], "available") for n in nodes if n["charger_kw"] > 0}


def estimate_segments(nodes, weather, traffic, vehicle=REFERENCE, factor_bp=FLOOR):
    """Replay may use lower actual consumption, planning enforces FLOOR separately."""
    factor = factor_bp / SCALE
    cumulative_energy = [0]
    cumulative_time = [0.0]
    for a, b in zip(nodes, nodes[1:]):
        km = b["km"] - a["km"]
        climb = b.get("ascent_m", max(0, b["elevation_m"] - a["elevation_m"]))
        highway = min(km, max(0, b.get("highway_km", 0)))
        kwh = ((km-highway) * vehicle.consumption_kwh_100km + highway * vehicle.highway_kwh_100km) / 100
        kwh *= (1.16 if weather == "rain" else 1) * (1.15 if traffic else 1)
        kwh += vehicle.loaded_kg * 9.81 * climb / (3_600_000 * .85)
        energy = math.ceil(kwh * factor / vehicle.battery_kwh * 1000)
        cumulative_energy.append(cumulative_energy[-1] + energy)
        minutes = b.get("segment_drive_min", km / 65 * 60)
        cumulative_time.append(cumulative_time[-1] + minutes * (1.45 if traffic else 1) * (1.07 if weather == "rain" else 1))
    return cumulative_energy, cumulative_time


def charging_minutes(arrival, target, charger_kw, vehicle):
    if arrival == target:
        return 0
    # Rated DC input capped by the example vehicle; above 80% taper to half power.
    low = max(0, min(target, 800) - arrival)
    high = target - arrival - low
    return 4 + math.ceil((low + 2 * high) / 1000 * vehicle.battery_kwh * 60 /
                         min(vehicle.charging_kw, charger_kw * .9))


def charge_target_for_minutes(arrival, minutes, charger_kw, vehicle):
    """Conservative maximum SOC in tenths, using the same charge curve as planning."""
    low, high = arrival, 1000
    while low < high:
        middle = (low + high + 1) // 2
        if charging_minutes(arrival, middle, charger_kw, vehicle) <= minutes:
            low = middle
        else:
            high = middle - 1
    return low


@dataclass
class Path:
    time: float
    legs: list
    stops: list


def best_schedule(nodes, battery, feed, segments, vehicle, charge_overrides=None):
    energies, times = segments
    charge_overrides = charge_overrides or {}
    forced_indices = {i for i, node in enumerate(nodes) if node["id"] in charge_overrides}
    states = [{} for _ in nodes]
    states[0][battery] = Path(0, [], [])
    for i, node in enumerate(nodes[:-1]):
        next_forced = min((forced for forced in forced_indices if forced > i), default=len(nodes))
        best_faster = math.inf
        for arrival, path in sorted(states[i].items(), reverse=True):
            if path.time >= best_faster:
                continue
            state = feed.get(node["id"])
            can_charge = state in ("available", "busy")
            if i in forced_indices:
                target = charge_target_for_minutes(arrival, charge_overrides[node["id"]],
                                                   node["charger_kw"], vehicle)
                if target == arrival:
                    continue
                targets = {target}
            else:
                targets = {arrival}
            if can_charge and i not in forced_indices:
                targets.update(range(50, 1001, 50))
                targets.update(RESERVE + e - energies[i] for e in energies[i + 1:])
            best_faster = path.time
            for target in sorted(t for t in targets if arrival <= t <= 1000):
                charge = (charge_overrides[node["id"]] if i in forced_indices else
                          charging_minutes(arrival, target, node["charger_kw"], vehicle))
                queue = 18 if charge and state == "busy" else 0
                stop = dict(id=node["id"], name=node["name"], charge_min=charge, queue_min=queue,
                            arrival_soc=arrival / 10, departure_soc=target / 10) if charge else None
                for j in range(i + 1, len(nodes)):
                    if j > next_forced:
                        break
                    dest = nodes[j]
                    remaining = target - energies[j] + energies[i]
                    if remaining < RESERVE:
                        break
                    if j != len(nodes) - 1 and feed.get(dest["id"]) not in ("available", "busy"):
                        continue
                    drive = (round(times[j] * 10) - round(times[i] * 10)) / 10
                    elapsed = round(path.time + queue + charge + drive, 1)
                    previous = states[j].get(remaining)
                    if previous and previous.time <= elapsed:
                        continue
                    leg = dict(from_id=node["id"], to_id=dest["id"], km=round(dest["km"] - node["km"], 2),
                               departure_soc=target / 10, arrival_soc=remaining / 10, drive_min=drive)
                    states[j][remaining] = Path(elapsed, path.legs + [leg], path.stops + ([stop] if stop else []))
    if not states[-1]:
        return None
    return min(states[-1].items(), key=lambda item: (item[1].time, len(item[1].legs), -item[0]))[1]


def match_amenities(stops, nodes):
    by_id = {n["id"]: n for n in nodes}
    for stop in stops:
        options = [a for a in by_id[stop["id"]]["amenities"] if 2*a["walk_min"] + a["visit_min"] <= stop["charge_min"]]
        best = max(options, key=lambda a: (a["visit_min"], -a["walk_min"]), default=None)
        stop["amenity"] = best["name"] if best else None
        if best:
            total = 2 * best["walk_min"] + best["visit_min"]
            stop["activity"] = dict(name=best["name"], walk_min=best["walk_min"], total_min=total,
                                    spare_min=stop["charge_min"] - total)
    return stops


def guard_reserve(path, battery):
    return bool(path is not None and battery >= RESERVE and
                all(min(l["arrival_soc"], l["departure_soc"]) >= RESERVE / 10 for l in path.legs))


# This registry is the planner's complete tool capability set. It has no write or network tool.
TOOLS = {fn.__name__: fn for fn in (station_feed, estimate_segments, best_schedule, match_amenities, guard_reserve)}


def plan(corridor, *, soc=58, weather="dry", start_id="start", statuses=None, traffic=False,
         vehicle=REFERENCE, charge_override=None, charge_overrides=None, budget_bp=FLOOR):
    if type(budget_bp) is not int or not FLOOR <= budget_bp <= 5 * SCALE:
        raise ValueError("invalid energy budget")
    if type(soc) not in (int, float) or not math.isfinite(soc) or not 0 <= soc <= 100:
        raise ValueError("invalid SOC")
    nodes = corridor["nodes"]
    indices = {n["id"]: i for i, n in enumerate(nodes)}
    if start_id not in indices or type(traffic) is not bool or weather not in ("dry", "rain"):
        raise ValueError("invalid trip inputs")
    trace = []

    def call(name, *args):
        result = TOOLS[name](*args)
        trace.append(name)
        return result

    feed = call("station_feed", nodes, {} if statuses is None else statuses)
    remaining = nodes[indices[start_id]:]
    if charge_override is not None:
        if type(charge_override) is not dict or set(charge_override) != {"station_id", "minutes"}:
            raise ValueError("invalid charge override")
        if charge_overrides is not None and type(charge_overrides) is not dict:
            raise ValueError("invalid charge override")
        charge_overrides = dict(charge_overrides or {})
        charge_overrides[charge_override["station_id"]] = charge_override["minutes"]
    if charge_overrides is None:
        charge_overrides = {}
    if (type(charge_overrides) is not dict or any(
            type(station_id) is not str or type(minutes) is not int or not 5 <= minutes <= 120 or
            station_id not in {n["id"] for n in remaining[:-1]} or feed.get(station_id) not in ("available", "busy")
            for station_id, minutes in charge_overrides.items())):
        raise ValueError("invalid charge override")
    segments = call("estimate_segments", remaining, weather, traffic, vehicle, budget_bp)
    battery = math.floor(soc * 10)
    path = call("best_schedule", remaining, battery, feed, segments, vehicle, charge_overrides) if battery >= RESERVE else None
    safe = call("guard_reserve", path, battery)
    result = dict(safe=safe, message="Chưa đủ dự phòng 10% cho hành trình này.", legs=[], stops=[],
                  total_min=0, min_soc=battery / 10, trace=trace, charge_overrides=charge_overrides)
    if safe:
        stops = call("match_amenities", path.stops, remaining)
        result.update(message="Từng chặng giữ đủ dự phòng pin theo mô hình.", legs=path.legs, stops=stops,
                      total_min=path.time, min_soc=min([battery/10] + [l["arrival_soc"] for l in path.legs]))
    return result
