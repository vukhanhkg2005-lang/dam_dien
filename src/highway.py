"""Portable energy regression. Training dependencies are never imported by the server."""
import hashlib
import json
import math
from dataclasses import dataclass, replace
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

    def forecast(self, vehicle, km, speed, temp, rain):
        """Transfer the relative speed response only. Rain is a separate PoC assumption."""
        factor = self.multiplier(speed, temp)
        if vehicle.id == "vf3" and speed > 100:
            raise ValueError("VF 3 chỉ mô phỏng tới 100 km/h.")
        if km <= 0:
            return None
        base = dict(self.anchors).get(vehicle.id, vehicle.highway_kwh_100km)
        weather_factor = 1.16 if rain else 1
        rate = base * factor * weather_factor
        budget = max(vehicle.highway_kwh_100km, base * factor)
        return dict(version=self.version, km=round(km, 1), speed=speed, temp_c=temp,
                    reference_rate=base, multiplier=factor, rate=round(rate, 2),
                    budget_rate=round(budget * weather_factor, 2),
                    kwh=round(rate * km / 100, 2), battery_pct=round(rate * km / vehicle.battery_kwh, 1),
                    delta_kwh=round((rate - base * weather_factor) * km / 100, 2))


def budget_vehicle(vehicle, forecast):
    """Rehydrate a trip without re-running training or loading a newer curve."""
    if not forecast:
        return vehicle
    rate = vehicle.highway_kwh_100km
    return replace(vehicle, highway_kwh_100km=rate * max(1., forecast["multiplier"]))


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
