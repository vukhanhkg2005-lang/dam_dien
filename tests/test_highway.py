import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from src.highway import MODEL, load_model


class HighwayTest(unittest.TestCase):
    def test_speed_effect_is_positive_and_anchored(self):
        curve = load_model()
        self.assertAlmostEqual(curve.multiplier(100, 25), 1)
        for temp in (5, 20, 25, 32):
            values = [curve.multiplier(speed, temp) for speed in range(80, 121)]
            self.assertGreater(min(values), 0)
            self.assertTrue(all(a < b for a, b in zip(values, values[1:])))
        self.assertGreater(curve.multiplier(100, 5), 1)
        for speed, temp in [(True, 25), (120, float("nan")), (79, 25), (121, 25), (100, 45)]:
            with self.assertRaises(ValueError):
                curve.multiplier(speed, temp)

    def test_model_integrity_and_eval(self):
        root = MODEL.parents[1]
        audit = json.loads((root / "eval/highway.json").read_text())
        self.assertEqual(audit["held_out_trips"], 61)
        self.assertEqual(sum(row["windows"] for row in audit["folds"]), 465)
        for key in ("all", "100+"):
            row = audit["metrics"][key]
            self.assertLess(row["model"]["mae"], row["constant"]["mae"])
            self.assertLess(row["model"]["trip_mae"], row["constant"]["trip_mae"])
        self.assertEqual(load_model().version, audit["model_sha256"][:12])
        (root / ".local").mkdir(exist_ok=True)
        with TemporaryDirectory(dir=root / ".local") as d:
            path = Path(d) / "model.json"
            path.write_bytes(MODEL.read_bytes() + b" ")
            with self.assertRaises(ValueError):
                load_model(path)
