"""Portable energy regression. Training dependencies are never imported by the server."""
import hashlib
import json
import math
from dataclasses import dataclass
from pathlib import Path

MODEL = Path(__file__).resolve().parents[1] / "models" / "highway.json"
AUDIT = MODEL.parents[1] / "eval" / "highway.json"
FEATURES = ["speed_squared", "cold_below_20", "heat_above_25"]


def features(kmh, temp_c):
    return (kmh / 100) ** 2, max(0, 20 - temp_c) / 10, max(0, temp_c - 25) / 10


@dataclass(frozen=True)
class Curve:
    version: str
    intercept: float
    weights: tuple
    anchors: tuple

    def predict(self, kmh, temp_c):
        return self.intercept + sum(w * x for w, x in zip(self.weights, features(kmh, temp_c)))

    def multiplier(self, kmh, temp_c):
        if (type(kmh) is not int or not 80 <= kmh <= 120
                or type(temp_c) not in (float, int) or not 5 <= temp_c <= 32):
            raise ValueError("Tốc độ mô phỏng từ 80–120 km/h, nhiệt độ từ 5–32 °C.")
        return self.predict(kmh, temp_c) / self.predict(100, 25)


def load_model(path=MODEL):
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    expected = json.loads(AUDIT.read_text(encoding="utf-8"))["model_sha256"]
    if digest != expected:
        raise ValueError("Energy model checksum mismatch")
    data = json.loads(raw)
    if data["features"] != FEATURES or data["schema"] != 1:
        raise ValueError("Unsupported model")
    w, base = data["weights"], data["intercept"]
    if (len(w) != len(FEATURES) or not all(math.isfinite(x) and 0 <= x <= 50 for x in [base, *w])
            or not base or not w[0]):
        raise ValueError("Invalid energy curve")
    return Curve(digest[:12], base, tuple(w), tuple(data["anchors"].items()))
