"""Trip-level empirical stress scenarios. No training dependencies at runtime."""
import hashlib
import json
from pathlib import Path

from .highway import MODEL

ARTIFACT = MODEL.with_name("risk.json")
REPORT = MODEL.parents[1] / "eval/risk_calibration.json"
SCALE = 10_000
FLOOR = 10_800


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
