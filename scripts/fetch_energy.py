"""Fetch pinned public data, retain only aggregate windows and reference ratings."""
import argparse
import csv
import hashlib
import io
import json
import math
import re
import tempfile
import urllib.request
import zipfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".local" / "ml"
OUT = ROOT / "data" / "energy"
SOURCES = {
    "bmw.zip": dict(
        url="https://www.kaggle.com/api/v1/datasets/download/atechnohazard/battery-and-heating-data-in-real-driving-cycles",
        sha256="fb59fa697344794321319c7e9d73968d563ee78500f2b173d445f78ff3cc40f5",
        original="https://doi.org/10.21227/6jr9-5235",
        credit="M. Steinstraeter, J. Buberger, D. Trifonov, Battery and Heating Data in Real Driving Cycles (2020)",
        license="https://creativecommons.org/licenses/by/4.0/"),
    "nrcan.csv": dict(
        url="https://open.canada.ca/data/dataset/98f1a129-f628-4ce4-b24d-6f16bf24dd64/resource/026e45b4-eb63-451f-b34f-d9308ea3a3d9/download/my2012-2027-battery-electric-vehicles.csv",
        sha256="f7d0843267250b7c119d115560252b8a8744de8b5ddad6e6e08aee947861f92f",
        original="https://open.canada.ca/data/en/dataset/98f1a129-f628-4ce4-b24d-6f16bf24dd64",
        credit="Contains information licensed under the Open Government Licence – Canada. Natural Resources Canada.",
        license="https://open.canada.ca/en/open-government-licence-canada"),
}


def verify(data, expected):
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("Source changed or damaged. Review the source before accepting a new checksum.")


def source(name, refresh):
    spec = SOURCES[name]
    target = CACHE / name
    if target.exists() and not refresh:
        raw = target.read_bytes()
    else:
        with urllib.request.urlopen(spec["url"], timeout=90) as response:
            raw = response.read(50_000_000)
    verify(raw, spec["sha256"])
    if refresh or not target.exists():
        tmp = target.with_suffix(".part")
        tmp.write_bytes(raw)
        tmp.replace(target)
    return raw


def summarize(points):
    """601 endpoints at 10 Hz. Do not clip negative battery power from regeneration."""
    if len(points) != 601 or not all(math.isfinite(x) for row in points for x in row):
        return None
    if any(abs(row[0] - points[0][0] - n / 10) > 1e-5 for n, row in enumerate(points)):
        return None
    if any(not (40 <= v <= 160 and 200 <= u <= 500 and -40 <= temp <= 60)
           for _, v, u, _, temp in points):
        return None

    def mean(series):
        return (sum(series[1:-1]) + (series[0] + series[-1]) / 2) / 600

    speed = mean([row[1] for row in points])
    if not 60 <= speed <= 140:
        return None
    watts = mean([-row[2] * row[3] for row in points])
    return dict(start_s=points[0][0], kmh=round(speed, 4),
                temp_c=round(mean([row[4] for row in points]), 4),
                kwh_100km=round(watts / (10 * speed), 5))


def windows(raw):
    rows, audit = [], Counter()
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        for path in sorted(archive.namelist()):
            if not re.fullmatch(r"Trip[AB]\d{2}\.csv", path):
                continue
            audit["files"] += 1
            with archive.open(path) as binary, io.TextIOWrapper(binary, encoding="latin1", newline="") as stream:
                reader = csv.reader(stream, delimiter=";")
                header = [s.strip().rstrip("]") for s in next(reader)]
                indices = [header.index(name) for name in ("Time [s", "Velocity [km/h", "Battery Voltage [V",
                                                           "Battery Current [A", "Ambient Temperature [°C")]
                points = []
                for record in reader:
                    if not record:
                        continue
                    points.append(tuple(float(record[i]) for i in indices))
                    audit["samples"] += 1
                    if len(points) == 601:
                        result = summarize(points)
                        if result:
                            rows.append({"trip": path[4:7], **result})
                        else:
                            audit["rejected_windows"] += 1
                        points = points[-1:]
    if len(rows) < 100 or len(set((r["trip"], r["start_s"]) for r in rows)) != len(rows):
        raise ValueError("Invalid or duplicate telemetry windows")
    audit["trips_used"] = len({r["trip"] for r in rows})
    audit["at_least_80_kmh"] = sum(r["kmh"] >= 80 for r in rows)
    audit["at_least_100_kmh"] = sum(r["kmh"] >= 100 for r in rows)
    return rows, audit


def ratings(raw):
    parsed = []
    for row in csv.DictReader(io.StringIO(raw.decode("latin1"))):
        city, highway = (float(row[f"{cycle} (kWh/100 km)"]) for cycle in ("City", "Highway"))
        if row["Fuel type"] != "B" or not (0 < city < 100 and 0 < highway < 100):
            raise ValueError("Unexpected NRCan data")
        parsed.append(dict(year=int(row["Model year"]), make=row["Make"].strip(), model=row["Model"].strip(),
                           category=row["Vehicle class"], city=city, highway=highway))
    if len(parsed) < 1000:
        raise ValueError("Incomplete ratings")
    return parsed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="Download again and verify before replacing cache")
    args = parser.parse_args()
    CACHE.mkdir(parents=True, exist_ok=True)
    trips, audit = windows(source("bmw.zip", args.refresh))
    cars = ratings(source("nrcan.csv", args.refresh))
    manifest = dict(sources=SOURCES, audit=audit, derived={})
    with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
        stage = Path(tmp)
        for name, rows in (("windows.csv", trips), ("bev.csv", cars)):
            with (stage / name).open("w", encoding="utf-8", newline="") as out:
                writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)
            digest = hashlib.sha256((stage / name).read_bytes()).hexdigest()
            manifest["derived"][name] = dict(rows=len(rows), sha256=digest)
        (stage / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
                                             encoding="utf-8", newline="\n")
        OUT.mkdir(parents=True, exist_ok=True)
        for name in ("windows.csv", "bev.csv", "manifest.json"):
            (stage / name).replace(OUT / name)
    print(audit, manifest["derived"])


if __name__ == "__main__":
    main()
