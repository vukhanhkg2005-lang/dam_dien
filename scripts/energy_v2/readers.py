"""Read the two checksum-pinned releases without extracting telemetry to disk."""
import csv
import datetime as dt
import hashlib
import io
import json
import math
import re
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter, defaultdict

from .sources import ARCHIVE, BASE, BMW, CACHE, RW, WINDOWS_SHA, acquire, digest
from .windows import Reject, measure, runs

BMW_FIELDS = dict(t="Time [s", kmh="Velocity [km/h", volts="Battery Voltage [V",
                  amps="Battery Current [A", ambient="Ambient Temperature [°C",
                  soc="SoC [%", battery="Battery Temperature [°C", heat="Heating Power CAN [kW",
                  ac="AirCon Power [kW", elevation="Elevation [m")
FIELD = dict(kmh="Speed", volts="Voltage", amps="Current", ambient="Temp_Ambient",
             soc="SoC_Real", odometer="Odometer", power="Power")
# Table A.10, doi:10.1016/j.est.2024.111030. Configured mass, nominal energy, max speed.
SPECS = {"Smart": (900, 17.6, 125), "Peugeot iOn": (1080, 16, 130),
         "Mitsubishi i-MiEV": (1080, 16, 130)}


def token(label):
    return hashlib.sha256(label.encode()).hexdigest()[:16]


def key(source, vehicle, trip, family, start_s):
    return dict(source=source, vehicle_id=source + "-" + token(vehicle),
                trip_id=source + "-" + token(f"{vehicle}/{trip}"), family=family, start_s=start_s)


def baseline():
    path = BMW / "windows.csv"
    manifest = json.loads((BMW / "manifest.json").read_bytes())
    if digest(path) != WINDOWS_SHA or manifest["derived"]["windows.csv"]["sha256"] != WINDOWS_SHA:
        raise ValueError("Unexpected v1 baseline")
    with path.open(encoding="utf8", newline="") as f:
        return [key("bmw", "i3", r["trip"], "BMW i3", float(r["start_s"])) |
                dict(kmh=float(r["kmh"]), ambient_c=float(r["temp_c"]),
                     kwh_100km=float(r["kwh_100km"]), duration_s=60, distance_km=float(r["kmh"])/60)
                for r in csv.DictReader(f)]


def notes(book):
    """Use only explicit, non-identifying categories in the trip overview."""
    with zipfile.ZipFile(io.BytesIO(book)) as z:
        strings = ["".join(x.itertext()) for x in ET.fromstring(z.read("xl/sharedStrings.xml"))]
        sheet = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
    result = {}
    for row in sheet.findall(".//{*}row"):
        values = {c.get("r").rstrip("0123456789"): strings[int(c.findtext("{*}v"))]
                  for c in row.findall("{*}c") if c.get("t") == "s"}
        if not re.fullmatch(r"Trip[AB]\d\d", values.get("A", "")):
            continue
        note = values.get("P", "").lower()
        load = re.search(r"\+\s*(\d+)\s*kg", note)
        traffic = next((tag for tag in ("rush hour", "little traffic") if tag in note), None)
        result[values["A"]] = dict(extra_load_note_kg=int(load[1]) if load else None,
                                    weather_note=values.get("D"), traffic_note=traffic)
    return result


def collect(data, hz, meta, audit, rows):
    audit["candidate_windows"] += 1
    try:
        row = measure(data, hz)
        if meta["source"] == "rwth":
            mass, capacity, top = SPECS[meta["family"]]
            if row["kmh"] > top:
                raise Reject("above_nominal_mean")
            row.update(mass_kg=mass, capacity_kwh=capacity)
    except Reject as error:
        audit["reject_window_" + str(error)] += 1
        return
    rows.append(row | meta)


def bmw():
    path = CACHE.parent / "bmw.zip"
    acquire(path, BASE)
    audit, rows = Counter(), []
    missing = dict.fromkeys(BMW_FIELDS, 0)
    with zipfile.ZipFile(path) as z:
        extra = notes(z.read("Overview.xlsx"))
        files = sorted(n for n in z.namelist() if re.fullmatch(r"Trip[AB]\d{2}\.csv", n))
        audit.update(raw_files=len(z.namelist()), telemetry_files=len(files), raw_trips=len(files), raw_vehicles=1)
        for name in files:
            # Same 601 observed endpoints and 600-sample stride as v1.
            with io.TextIOWrapper(z.open(name), encoding="latin1", newline="") as f:
                reader = csv.reader(f, delimiter=";")
                header = [s.strip().rstrip("]") for s in next(reader)]
                indices = {k: header.index(v) for k, v in BMW_FIELDS.items()}
                samples = []
                for record in reader:
                    if not record:
                        continue
                    audit["field_rows"] += 1
                    samples.append(record)
                    if len(samples) == 601:
                        data = {k: [float(r[i]) if i < len(r) and r[i] else math.nan for r in samples]
                                for k, i in indices.items()}
                        for k, values in data.items():
                            missing[k] += sum(not math.isfinite(v) for v in values[:-1])
                        meta = key("bmw", "i3", name[4:7], "BMW i3", data["t"][0])
                        collect(data, 10, meta | extra.get(name[:-4], {}), audit, rows)
                        samples = samples[-1:]
                audit["unused_tail_intervals"] += max(0, len(samples) - 1)
                for k, i in indices.items():
                    missing[k] += sum(i >= len(r) or not r[i] or not math.isfinite(float(r[i]))
                                      for r in samples)
    audit["missing_field_samples"] = missing
    return rows, dict(audit)


def start_second(stamp):
    # Naive wall-clock on the same local scale as time_num. No timezone conversion.
    delta = dt.datetime.fromisoformat(stamp) - dt.datetime(1970, 1, 1)
    if delta.microseconds:
        raise ValueError("Expected integer-second metadata")
    return int(delta.total_seconds())


def intervals(records, audit):
    ordered = sorted((start_second(r["starttime"]), i, r) for i, r in enumerate(records))
    conflicted, seen = set(), {}
    last_end, last_id = -math.inf, None
    for start, i, r in ordered:
        trip_id = r["trip_id"]
        if trip_id in seen:
            conflicted.update((seen[trip_id], i))
        seen[trip_id] = i
        end = start + (r["duration_seconds"] or 0)
        if start < last_end:
            conflicted.update((last_id, i))
        if end > last_end:
            last_end, last_id = end, i
    for start, i, r in ordered:
        if i in conflicted:
            audit["reject_trip_overlap_or_duplicate"] += 1
        elif not r["duration_seconds"] or r["duration_seconds"] < 60:
            audit["reject_trip_short"] += 1
        else:
            yield start, start + math.floor(r["duration_seconds"]), r


def vehicle_windows(arrays, vehicle, records, audit, rows):
    import numpy as np
    seconds = (arrays.pop("time_num") - 719529) * 86400
    t = np.rint(seconds).astype(np.int64)
    if not np.all(np.isfinite(seconds)) or np.max(abs(seconds - t)) > .001 or np.any(np.diff(t) < 0):
        raise ValueError("Invalid field clock. Quarantine this release.")
    duplicated = np.diff(t) == 0
    duplicate_sample = np.r_[duplicated, False] | np.r_[False, duplicated]
    audit["duplicate_samples"] += int(duplicate_sample.sum())
    speed = arrays["kmh"]
    family = {"Smart": "Smart", "iOn": "Peugeot iOn", "iMiEV": "Mitsubishi i-MiEV"}[vehicle.split("-")[0]]
    for start, end, record in intervals(records, audit):
        lo, hi = int(t.searchsorted(start)), int(t.searchsorted(end, side="right"))
        if hi - lo < 61:
            audit["reject_trip_insufficient_field"] += 1
            continue
        odo = arrays["odometer"][lo]
        odo_start = record["odometer_start"]
        if odo_start is not None and np.isfinite(odo) and abs(odo - odo_start) > 1:
            audit["reject_trip_odometer"] += 1
            continue
        if odo_start is None or not np.isfinite(odo):
            audit["trip_without_odometer_check"] += 1
        ts, v = t[lo:hi], speed[lo:hi]
        audit["matched_field_rows"] += len(ts)
        audit["in_trip_gaps"] += int(np.count_nonzero(np.diff(ts) > 1))
        audit["missing_speed_rows"] += int(np.isnan(v).sum())
        audit["stationary_rows"] += int((v == 0).sum())
        moving = (v >= 40) & (v <= 160) & ~duplicate_sample[lo:hi]
        audit["motion_rows"] += int(moving.sum())
        count = len(rows)
        for offset in runs(ts.tolist(), moving.tolist(), audit):
            i = offset + lo
            data = {k: a[i:i+61].tolist() for k, a in arrays.items()}
            data["t"] = t[i:i+61].tolist()
            meta = key("rwth", vehicle, int(record["trip_id"]), family, int(t[i]) - start)
            collect(data, 1, meta, audit, rows)
        if len(rows) == count:
            audit["reject_trip_no_qualified_window"] += 1


def rwth():
    import numpy as np
    import pyarrow as pa
    import pyarrow.parquet as pq
    path = CACHE / RW
    acquire(path, ARCHIVE)
    audit, rows, trips = Counter(), [], defaultdict(list)
    with zipfile.ZipFile(path) as z:
        audit["raw_files"] = sum(not item.is_dir() for item in z.infolist())
        # Count all four databases, but admit only one resolution of trip metadata.
        for name in sorted(z.namelist()):
            if not name.endswith(".parquet"):
                continue
            group = name.split("/")[0]
            file = pq.ParquetFile(pa.BufferReader(z.read(name)))
            audit[group + "_files"] += 1
            audit[group + "_rows"] += file.metadata.num_rows
            if name.endswith("_datafile.parquet"):
                audit["trip_files"] += 1
                for r in file.read().to_pylist():
                    trips[r["vehicle"]].append(r)
        audit["raw_trips"] = sum(map(len, trips.values()))
        audit["raw_vehicles"] = len(trips)
        audit["field_rows"] = audit.pop("field_test_rows")
        audit["telemetry_files"] = audit.pop("field_test_files")
        if audit["telemetry_files"] != len(trips):
            raise ValueError("Vehicle metadata mismatch")
        missing = Counter()
        for vehicle, records in sorted(trips.items()):
            field = pq.ParquetFile(pa.BufferReader(z.read(f"field_test/{vehicle}.parquet"))).read()
            arrays = {k: field[col].to_numpy() for k, col in FIELD.items()}
            arrays["time_num"] = field["time_num"].to_numpy()
            for k, a in arrays.items():
                missing[k] += int(np.count_nonzero(~np.isfinite(a)))
            vehicle_windows(arrays, vehicle, records, audit, rows)
        audit["missing_field_samples"] = dict(missing)
    return rows, dict(audit)
