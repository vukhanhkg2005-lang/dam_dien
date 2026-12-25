"""Trip-level empirical stress scenarios. No training dependencies at runtime."""
import hashlib
import json
import math

from .highway import MODEL
from .planner import FLOOR, RESERVE, SCALE, charge_target_for_minutes, estimate_segments

ARTIFACT = MODEL.with_name("risk.json")
REPORT = MODEL.parents[1] / "eval/risk_calibration.json"
MODES = {"fast": None, "balanced": 80, "cautious": 95}


def quantile(ordered, percent):
    """Finite-sample upper order statistic. Never invent missing tail support."""
    rank = ((len(ordered) + 1) * percent + 99) // 100
    if not 1 <= rank <= len(ordered):
        raise ValueError("Insufficient calibration trips")
    return ordered[rank - 1]


def load_scores(path=ARTIFACT):
    raw = path.read_bytes()
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    if hashlib.sha256(raw).hexdigest() != report["risk_sha256"]:
        raise ValueError("Risk calibration checksum mismatch")
    artifact = json.loads(raw)
    if artifact["schema"] != 1 or artifact["model_sha256"] != hashlib.sha256(MODEL.read_bytes()).hexdigest():
        raise ValueError("Calibration does not match energy model")
    scores = tuple(artifact["ratios_bp"])
    if not valid_scores(scores):
        raise ValueError("Invalid calibration trips")
    return scores


def valid_scores(scores):
    return (isinstance(scores, (tuple, list)) and 19 <= len(scores) <= 512
            and all(type(x) is int and 0 < x <= 5 * SCALE for x in scores)
            and list(scores) == sorted(scores))


def policy(mode, scores):
    """Freeze the empirical distribution so upgrades cannot change an approved trip."""
    if mode not in MODES or not valid_scores(scores):
        raise ValueError("Invalid risk policy")
    version = hashlib.sha256(json.dumps(list(scores)).encode()).hexdigest()[:16]
    return dict(mode=mode, version=version, scores=list(scores))


def margin(snapshot):
    if snapshot is None:
        return FLOOR
    if snapshot != policy(snapshot["mode"], snapshot["scores"]):
        raise ValueError("Invalid risk snapshot")
    level = MODES[snapshot["mode"]]
    return max(FLOOR, quantile(snapshot["scores"], level)) if level else FLOOR


def replay(route, vehicle, soc, weather, traffic, candidate, scores):
    """Exhaust the empirical distribution using one correlated shock per journey.

    Charge by the scheduled minutes at actual arrival SOC. Never credit the
    planned departure target to a car that arrived with less energy.
    """
    if not candidate["safe"] or not scores:
        raise ValueError("A validated plan and stress scenarios are required")
    nodes = route["nodes"]
    indices = {n["id"]: i for i, n in enumerate(nodes)}
    minutes = {s["id"]: s["charge_min"] for s in candidate["stops"]}
    legs = [(indices[l["from_id"]], indices[l["to_id"]], minutes.get(l["from_id"]))
            for l in candidate["legs"]]
    before = after = 0
    for bp in scores:
        energy, _ = estimate_segments(nodes, weather, traffic, vehicle, bp)
        battery = math.floor(soc * 10)
        charged = False
        for start, end, duration in legs:
            if duration:
                charged = True
                battery = charge_target_for_minutes(battery, duration, nodes[start]["charger_kw"], vehicle)
            battery -= energy[end] - energy[start]
            if battery < RESERVE:
                if charged:
                    after += 1
                else:
                    before += 1
                break
    return dict(trials=len(scores), breaches=before+after, before_charge=before, after_charge=after)
