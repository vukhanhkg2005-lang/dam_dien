"""Deterministic membership, leakage checks, coverage and label diagnostics."""
import csv
import hashlib
import io
import math
from collections import defaultdict

TEXT = {"source", "vehicle_id", "trip_id", "family", "split", "weather_note", "traffic_note", "road_type"}
KEYS = ["source", "vehicle_id", "family", "trip_id", "start_s", "split"]
PARTITIONS = ("train", "calibration", "final", "external")
GROUPS = ("all", "ge80", "ge100", "ge120", "gt25", "ge30", "ge100_gt25", "ge100_ge30")


def membership(rows):
    vehicles = sorted({r["vehicle_id"] for r in rows if r["source"] == "rwth"})
    if len(vehicles) != 9 or {r["source"] for r in rows} != {"bmw", "rwth"}:
        raise ValueError("Incomplete or unexpected source population")
    groups = {r["vehicle_id"]: "external" for r in rows if r["source"] == "bmw"}
    for i, v in enumerate(vehicles, 1):
        groups[v] = "train" if i % 2 else ("calibration" if i % 4 == 2 else "final")
    return groups


def verify_partitions(rows):
    vehicles, trips, stops = {}, {}, {}
    for r in sorted(rows, key=lambda x: x["start_s"]):
        vehicle, trip, split = (r[k] for k in ("vehicle_id", "trip_id", "split"))
        if split not in PARTITIONS or (r["source"] == "bmw") != (split == "external"):
            raise ValueError("Source holdout violation")
        if vehicles.setdefault(vehicle, split) != split or trips.setdefault(trip, vehicle) != vehicle:
            raise ValueError("Vehicle or trip leakage")
        if r["start_s"] < stops.get(trip, 0) or r["duration_s"] != 60:
            raise ValueError("Overlapping or duplicate windows")
        stops[trip] = r["start_s"] + r["duration_s"]


def csv_bytes(rows):
    out = io.StringIO(newline="")
    columns = KEYS + sorted(set(rows[0]) - set(KEYS))
    writer = csv.DictWriter(out, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    for r in sorted(rows, key=lambda x: (x["vehicle_id"], x["trip_id"], x["start_s"])):
        if len(r) != len(columns) or any(isinstance(x, float) and not math.isfinite(x) for x in r.values()):
            raise ValueError("Inconsistent or non-finite output")
        writer.writerow(r)
    return out.getvalue().encode()


def decode(raw):
    def value(k, x):
        if not x:
            return None
        if k in TEXT:
            return x
        return float(x) if "." in x or "e" in x.lower() else int(x)
    return [{k: value(k, v) for k, v in r.items()}
            for r in csv.DictReader(io.StringIO(raw.decode(), newline=""))]


def counts(rows):
    return dict(windows=len(rows), trips=len({r["trip_id"] for r in rows}),
                vehicles=len({r["vehicle_id"] for r in rows}))


def coverage(rows):
    groups = defaultdict(list)
    for row in rows:
        speed, t = row["kmh"], row["ambient_c"]
        flags = (True, speed >= 80, speed >= 100, speed >= 120, t is not None and t > 25,
                 t is not None and t >= 30, speed >= 100 and t is not None and t > 25,
                 speed >= 100 and t is not None and t >= 30)
        for name, include in zip(GROUPS, flags, strict=True):
            if include:
                groups[name].append(row)
    return {k: counts(groups[k]) for k in GROUPS}


def total(rows, field):
    return round(math.fsum(r[field] for r in rows), 6)


def profiles(rows):
    """Contiguous intervals only. Never estimate the missing part of a journey."""
    result = []
    previous = None
    for r in sorted(rows, key=lambda x: (x["trip_id"], x["start_s"])):
        if (r["trip_id"], r["start_s"]) != previous:
            result.append(dict(trip_id=r["trip_id"], vehicle_id=r["vehicle_id"], split=r["split"],
                               start_s=r["start_s"], duration_s=0, distance_km=0., odometer_delta_km=0.))
        p = result[-1]
        p["duration_s"] += r["duration_s"]
        p["distance_km"] += r["distance_km"]
        if p["odometer_delta_km"] is not None and r["odometer_delta_km"] is not None:
            p["odometer_delta_km"] += r["odometer_delta_km"]
        else:
            p["odometer_delta_km"] = None
        previous = r["trip_id"], r["start_s"] + r["duration_s"]
    for p in result:
        p["kmh"] = 3600 * p["distance_km"] / p["duration_s"]
    return result


def summary(rows):
    def extent(key):
        values = [r[key] for r in rows if r[key] is not None]
        return [min(values), max(values)] if values else None
    missing = {k: sum(r[k] is None for r in rows) for k in rows[0]}
    return dict(coverage=coverage(rows), km=total(rows, "distance_km"),
                duration_s=sum(r["duration_s"] for r in rows), speed_kmh=extent("kmh"),
                ambient_c=extent("ambient_c"), missing_count=missing,
                missing_fraction={k: round(v / len(rows), 6) for k, v in missing.items()})


def diagnostics(rows):
    result = dict(negative_windows=sum(r["net_kwh"] < 0 for r in rows),
                  windows_with_regen=sum(r["regen_kwh"] > 0 for r in rows),
                  net_kwh=total(rows, "net_kwh"), regen_kwh=total(rows, "regen_kwh"))
    soc = [r for r in rows if None not in (r["soc_start_pct"], r["soc_end_pct"])]
    drop = [r["soc_start_pct"] - r["soc_end_pct"] for r in soc]
    if not soc or sum(drop) <= 0 or total(soc, "net_kwh") <= 0:
        raise ValueError("Check current polarity against SoC drop")
    result.update(paired_soc_windows=len(soc), mean_soc_drop_pct=round(math.fsum(drop) / len(soc), 6))
    for key, integrated in [("power_check_kwh", "net_kwh"), ("odometer_delta_km", "distance_km")]:
        pairs = [r for r in rows if r[key] is not None]
        if pairs:
            a, b = total(pairs, key), total(pairs, integrated)
            result[key] = dict(windows=len(pairs), reference=a, integrated=b,
                               relative_difference_pct=round(100 * (b - a) / a, 5),
                               mae=round(math.fsum(abs(r[key] - r[integrated]) for r in pairs) / len(pairs), 7))
    runs = profiles(rows)
    long = [r for r in runs if r["distance_km"] >= 5 and r["odometer_delta_km"] is not None]
    result["profiles"] = dict(contiguous=len(runs), paired_ge5km=len(long),
                              integrated_ge5km=total(long, "distance_km"),
                              odometer_ge5km=total(long, "odometer_delta_km"))
    return result


def split_manifest(rows, digest):
    verify_partitions(rows)
    assigned = membership(rows)
    if any(assigned[r["vehicle_id"]] != r["split"] for r in rows):
        raise ValueError("Split assignment changed")
    groups = {}
    for name in PARTITIONS:
        selected = [r for r in rows if r["split"] == name]
        groups[name] = dict(vehicle_ids=sorted({r["vehicle_id"] for r in selected}),
                            trips_sha256=hashlib.sha256("\n".join(sorted({r["trip_id"] for r in selected})).encode()).hexdigest(),
                            windows_sha256=hashlib.sha256(csv_bytes(selected)).hexdigest(),
                            coverage=coverage(selected))
    return dict(frozen=True, csv_sha256=digest,
                rule="Sort RWTH vehicle IDs by SHA-256 prefix. 1-based odd=train, 2 mod 4=calibration, "
                     "0 mod 4=final. BMW is external to RWTH only. No window-level sampling.",
                splits=groups)


def quality(rows, base, audits):
    bmw = [r for r in rows if r["source"] == "bmw"]
    rwth = [r for r in rows if r["source"] == "rwth"]
    original = {(r["trip_id"], r["start_s"]): r for r in base}
    if len(bmw) != len(original):
        raise ValueError("BMW baseline count changed")
    for row in bmw:
        ref = original[row["trip_id"], row["start_s"]]
        for key, eps in (("kmh", .000051), ("ambient_c", .000051), ("kwh_100km", .0000051)):
            if abs(ref[key] - row[key]) > eps:
                raise ValueError("BMW baseline mismatch " + key)
    for name, subset in (("bmw", bmw), ("rwth", rwth)):
        audit = audits[name]
        rejected = sum(n for k, n in audit.items() if k.startswith("reject_window_"))
        if len(subset) + rejected != audit["candidate_windows"]:
            raise ValueError("Unaccounted candidate windows")
        if name == "rwth":
            rejected_trips = sum(n for k, n in audit.items() if k.startswith("reject_trip_"))
            if counts(subset)["trips"] + rejected_trips != audit["raw_trips"]:
                raise ValueError("Unaccounted trip metadata")
    for row in rows:
        if (abs(row["kmh"]/60 - row["distance_km"]) > 1e-7 or
                abs(row["kwh_100km"] * row["distance_km"] / 100 - row["net_kwh"]) > 1e-7):
            raise ValueError("Inconsistent distance or label")
    return dict(baseline=summary(base), bmw=summary(bmw), rwth=summary(rwth), combined=summary(rows),
                labels={"bmw": diagnostics(bmw), "rwth": diagnostics(rwth)},
                by_family={f: summary([r for r in rows if r["family"] == f])
                           for f in sorted({r["family"] for r in rows})},
                ingestion=audits)
