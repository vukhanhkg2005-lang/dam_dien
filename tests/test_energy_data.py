import csv
import json
import unittest
from pathlib import Path

from scripts.fetch_energy import summarize, verify

DATA = Path(__file__).resolve().parents[1] / "data" / "energy"


class EnergyDataTest(unittest.TestCase):
    def test_motion_filter_and_regenerative_energy(self):
        # 100 km/h for 60 s at 20 kW consumes 20 kWh/100 km.
        points = [(n / 10, 100, 400, -50, 25) for n in range(601)]
        self.assertAlmostEqual(summarize(points)["kwh_100km"], 20)
        self.assertIsNone(summarize([(t, 0, u, 90, c) for t, v, u, i, c in points]))
        for n in range(100, 200):
            points[n] = (n / 10, 100, 400, 25, 25)
        self.assertAlmostEqual(summarize(points)["kwh_100km"], 15)
        self.assertIsNone(summarize(points[:280] + points[281:]))
        points[31] = (3.1, 100, float("nan"), 25, 25)
        self.assertIsNone(summarize(points))

    def test_checksum_failure_stops_refresh(self):
        with self.assertRaises(ValueError):
            verify(b"wrong file", "0" * 64)

    def test_snapshot_and_sources(self):
        meta = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
        for name, item in meta["derived"].items():
            verify((DATA / name).read_bytes(), item["sha256"])
        with (DATA / "windows.csv").open(encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), len({(r["trip"], r["start_s"]) for r in rows}))
        self.assertEqual(len(rows), meta["derived"]["windows.csv"]["rows"])
        self.assertGreater(len({r["trip"] for r in rows if float(r["kmh"]) >= 100}), 10)
        with (DATA / "bev.csv").open(encoding="utf-8") as f:
            ratings = list(csv.DictReader(f))
        self.assertGreater(len(ratings), 1000)
        eco = {r["model"]: float(r["highway"]) for r in ratings if r["make"] == "VinFast" and r["year"] == "2024"}
        self.assertEqual(eco["VF8 ECO"], 29.5)
        self.assertEqual(eco["VF9 ECO"], 29.5)
