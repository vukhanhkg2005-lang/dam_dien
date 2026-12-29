"""Read an immutable energy release at startup. No registry client in the API."""
import hashlib
import json
import math
import re
from pathlib import Path

from .highway import FEATURES, Curve
from .risk import valid_scores
from .vehicles import VEHICLES

ROOT = Path(__file__).resolve().parents[1]
RELEASES = ROOT / ".local" / "releases"
FILES = ("models/highway.json", "models/risk.json", "eval/highway.json", "eval/risk_calibration.json")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def read_bundle(folder):
    # Keep exact bytes, including line endings, for the existing audit hashes.
    return {key: (folder / key).read_bytes().decode("utf-8") for key in FILES}


def unpack(bundle) -> tuple[Curve, tuple[int, ...]]:
    """Validate both audit links and the calibration-to-curve link before use."""
    try:
        if set(bundle) != set(FILES):
            raise ValueError("Incomplete package")
        model, risk, audit, report = (json.loads(bundle[key]) for key in FILES)
        model_id, risk_id = (digest(bundle[key].encode()) for key in FILES[:2])
        if (model_id != audit["model_sha256"] or risk_id != report["risk_sha256"]
                or risk["model_sha256"] != model_id):
            raise ValueError("Model, calibration or audit digest mismatch")
        base, weights = model["intercept"], model["weights"]
        expected = {key: VEHICLES[key].highway_kwh_100km for key in ("vf8", "vf9")}
        if (model["schema"] != 1 or risk["schema"] != 1 or model["features"] != FEATURES
                or model["anchors"] != expected or not isinstance(weights, list)
                or len(weights) != len(FEATURES) or not base or not weights[0]
                or not all(type(x) in (int, float) and math.isfinite(x) and 0 <= x <= 50
                           for x in (base, *weights)) or not valid_scores(risk["ratios_bp"])):
            raise ValueError("Invalid release parameters")
        return Curve(model_id[:12], base, tuple(weights), tuple(expected.items())), tuple(risk["ratios_bp"])
    except (AttributeError, KeyError, TypeError, OverflowError) as error:
        raise ValueError("Malformed model package") from error


def pointer(root):
    try:
        raw = (root / "active.json").read_bytes()
    except FileNotFoundError:
        return None
    data = json.loads(raw)
    if not isinstance(data, dict) or not isinstance(data.get("current"), dict):
        raise ValueError("Invalid release pointer")
    return data


def read_release(root, ref):
    key = ref.get("sha256")
    if not isinstance(key, str) or not re.fullmatch("[a-f0-9]{64}", key):
        raise ValueError("Invalid release digest")
    try:
        raw = (root / f"{key}.json").read_bytes()
    except OSError as error:
        raise ValueError("Unavailable release") from error
    if digest(raw) != key:
        raise ValueError("Release digest mismatch")
    return json.loads(raw)


def load_active(root: Path = RELEASES) -> tuple[Curve, tuple[int, ...]] | None:
    """None selects the shipped default. An invalid active release must fail closed."""
    try:
        data = pointer(root)
        return unpack(read_release(root, data["current"])) if data is not None else None
    except OSError as error:
        raise ValueError("Unreadable release pointer") from error
