"""Replay proposed charge and drive transitions against trusted route data."""
import math
from dataclasses import dataclass

from ..planner import RESERVE, charging_minutes, estimate_segments
from ..risk import margin


@dataclass(frozen=True)
class Violation:
    reason: str
    station: str | None = None


def validate_plan(route, vehicle, trip, candidate):
    if not candidate or candidate.get("safe") is not True:
        return Violation("unreachable")
    try:
        return _replay(route, vehicle, trip, candidate)
    except (KeyError, TypeError, ValueError, OverflowError, IndexError):
        return Violation("invalid_plan")


def _tenths(soc):
    if type(soc) not in (int, float) or not 0 <= soc <= 100 or not math.isfinite(soc):
        raise ValueError("invalid plan SOC")
    return round(soc * 10)


def _replay(route, vehicle, trip, candidate):
    nodes = route["nodes"]
    indices = {node["id"]: index for index, node in enumerate(nodes)}
    energy, _ = estimate_segments(nodes, trip["weather"], trip["traffic"], vehicle, margin(trip.get("risk")))
    current = indices[trip["checkpoint"]]
    battery = math.floor(trip["soc"] * 10)
    if battery < RESERVE:
        return Violation("reserve")
    min_soc = battery
    stops = {stop["id"]: stop for stop in candidate["stops"]}
    if len(stops) != len(candidate["stops"]):
        return Violation("duplicate_station")
    for leg in candidate["legs"]:
        start = nodes[current]
        if leg["from_id"] != start["id"] or indices[leg["to_id"]] <= current:
            return Violation("discontinuity")
        if stop := stops.pop(start["id"], None):
            if (not start["charger_kw"] or not trip["feed_available"]
                    or trip["statuses"].get(start["id"]) in ("offline", "full")):
                return Violation("station_unavailable", start["id"])
            target = _tenths(stop["departure_soc"])
            minutes = stop["charge_min"]
            if (_tenths(stop["arrival_soc"]) != battery or target <= battery
                    or type(minutes) not in (int, float) or not math.isfinite(minutes)
                    or minutes < charging_minutes(battery, target, start["charger_kw"], vehicle)):
                return Violation("invalid_charge", start["id"])
            battery = target
        if battery != _tenths(leg["departure_soc"]):
            return Violation("departure_energy")
        destination = indices[leg["to_id"]]
        battery -= energy[destination] - energy[current]
        if battery < RESERVE or battery != _tenths(leg["arrival_soc"]):
            return Violation("arrival_energy", start["id"] if start["charger_kw"] else None)
        min_soc = min(min_soc, battery)
        current = destination
    if current != len(nodes) - 1 or stops or _tenths(candidate["min_soc"]) != min_soc:
        return Violation("incomplete")
    return None
