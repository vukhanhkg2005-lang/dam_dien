"""Measure one moving window. Units at ingress: seconds, km/h, °C, V, A, W, km.

Both admitted sources use negative pack current during discharge. Positive
current during braking MUST remain in the signed integral.
"""
import math


class Reject(ValueError):
    """A mutually exclusive reason to reject a candidate interval."""


def runs(seconds, moving, stats=None):
    """Start at the first moving sample of each uninterrupted 1 Hz run, within one trip."""
    if len(seconds) != len(moving):
        raise ValueError("Unaligned signals")
    start = None
    for i, ok in enumerate(moving):
        if start is not None and (not ok or seconds[i] - seconds[i-1] != 1):
            if stats is not None:
                stats["unused_moving_seconds"] += i - 1 - start
            start = None
        if ok:
            if start is None:
                start = i
            if i - start == 60:
                yield start
                start = i
    if start is not None and stats is not None:
        stats["unused_moving_seconds"] += len(seconds) - 1 - start


def finite(x):
    return x is not None and math.isfinite(x)


def integral(y, dt):
    return math.fsum((a + b) * step * 0.5 for a, b, step in zip(y, y[1:], dt, strict=False))


def recovered(a, b, seconds):
    """Negative area of linearly interpolated power, including a zero crossing."""
    low, high = sorted((a, b))
    if low >= 0:
        return 0.0
    if high <= 0:
        return -(low + high) * seconds / 2
    return low * low * seconds / (2 * (high - low))


def measure(data, hz, mode="driving"):
    if mode != "driving":
        raise Reject("mode")
    t, v, u, amps = (data[k] for k in ("t", "kmh", "volts", "amps"))
    if hz not in (1, 10) or any(len(x) != len(t) for x in data.values()):
        raise Reject("alignment")
    if len(t) != 60 * hz + 1 or not all(map(finite, t)):
        raise Reject("missing_timestamp")
    dt = [b - a for a, b in zip(t, t[1:])]
    if abs(t[-1] - t[0] - 60) > 1e-5 or any(abs(s * hz - 1) > 0.2 for s in dt):
        raise Reject("cadence")
    if not all(finite(x) for series in (v, u, amps) for x in series):
        raise Reject("missing_required")
    if min(v) < 40 or max(v) > 160:
        raise Reject("motion")
    distance = integral(v, dt) / 3600
    speed = distance * 60
    if distance < 0.01 or not 60 <= speed <= 140:
        raise Reject("mean_speed")
    if min(u) < 200 or max(u) > 500 or max(map(abs, amps)) > 500:
        raise Reject("electrical")
    accelerations = [(b - a) / (3.6 * s) for a, b, s in zip(v, v[1:], dt)]
    if max(map(abs, accelerations)) > 12:
        raise Reject("acceleration")
    power = [-a * b for a, b in zip(u, amps)]
    net = integral(power, dt) / 3_600_000
    regen = math.fsum(recovered(a, b, s) for a, b, s in zip(power, power[1:], dt)) / 3_600_000

    def available(key, lo=-math.inf, hi=math.inf):
        return key in data and all(finite(x) and lo <= x <= hi for x in data[key])

    def mean(key, lo, hi):
        return integral(data[key], dt) / 60 if available(key, lo, hi) else None

    def endpoint(key, index):
        if key in data:
            value = data[key][index]
            if finite(value) and 0 <= value <= 100:
                return value
        return None

    check_kwh = odo_km = None
    if available("power"):
        if any(abs(x + p) > max(1000, 0.05 * abs(p)) for x, p in zip(data["power"], power)):
            raise Reject("power_mismatch")
        check_kwh = -integral(data["power"], dt) / 3_600_000
    if available("odometer"):
        odo = data["odometer"]
        odo_km = odo[-1] - odo[0]
        # Whole-km odometer, so differencing endpoints has up to 1 km quantization error.
        if any(b < a or b - a > 1 for a, b in zip(odo, odo[1:])) or abs(odo_km - distance) > 1 + 0.2 * distance:
            raise Reject("odometer_mismatch")
    elev_delta = None
    if available("elevation", -500, 6000):
        elev_delta = data["elevation"][-1] - data["elevation"][0]
    row = dict(
        duration_s=60, distance_km=distance, kmh=speed, kmh_squared=speed**2,
        speed_sd_kmh=math.sqrt(integral([(s - speed)**2 for s in v], dt) / 60),
        accel_ms2=math.fsum(max(0, a) * s for a, s in zip(accelerations, dt)) / 60,
        decel_ms2=math.fsum(max(0, -a) * s for a, s in zip(accelerations, dt)) / 60,
        stopped_fraction=integral([float(x < 1) for x in v], dt) / 60,
        fraction_ge100=integral([float(x >= 100) for x in v], dt) / 60,
        ambient_c=mean("ambient", -40, 60), battery_c=mean("battery", -40, 90),
        soc_start_pct=endpoint("soc", 0), soc_end_pct=endpoint("soc", -1),
        heating_kw=mean("heat", 0, 20), ac_kw=mean("ac", 0, 20),
        elevation_delta_m=elev_delta, voltage_v=integral(u, dt) / 60,
        discharge_a=-integral(amps, dt) / 60, net_kwh=net, regen_kwh=regen,
        power_check_kwh=check_kwh, odometer_delta_km=odo_km, kwh_100km=100 * net / distance,
        humidity_pct=None, mass_kg=None, capacity_kwh=None, payload_kg=None, occupants=None,
        extra_load_note_kg=None, wind_ms=None, slope_pct=None, rain_mm_h=None,
        weather_note=None, traffic_note=None, road_type=None, gps=None,
    )
    return {key: round(value, 8) if isinstance(value, float) else value for key, value in row.items()}
