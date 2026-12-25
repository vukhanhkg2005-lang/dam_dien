import hashlib
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from src import risk

ROOT = Path(__file__).resolve().parents[1]


class CalibrationTest(unittest.TestCase):
    def test_finite_rank_no_interpolation_and_no_silent_truncation(self):
        self.assertEqual(risk.quantile(list(range(1, 21)), 95), 20)
        self.assertEqual(risk.quantile(list(range(1, 21)), 80), 17)
        with self.assertRaises(ValueError):
            risk.quantile([1, 2], 95)

    def test_every_outer_trip_has_independent_intervals(self):
        scores = risk.load_scores()
        report = json.loads((ROOT / "eval/risk_calibration.json").read_text())
        self.assertEqual(len(set(row["trip"] for row in report["outer"])), len(scores))
        self.assertEqual(len(scores), 61)
        self.assertEqual(report["pair_fits"], 61 * 60 // 2)
        self.assertEqual(report["interval95_hits"], sum(
            row["low"] <= row["observed"] <= row["high"] for row in report["outer"]))
        self.assertEqual(report["risk_sha256"], hashlib.sha256(risk.ARTIFACT.read_bytes()).hexdigest())
        self.assertEqual(sorted(scores), list(scores))
        (ROOT / ".local").mkdir(exist_ok=True)
        with TemporaryDirectory(dir=ROOT / ".local") as tmp:
            copy = Path(tmp) / "risk.json"
            copy.write_bytes(risk.ARTIFACT.read_bytes() + b" ")
            with self.assertRaises(ValueError):
                risk.load_scores(copy)
