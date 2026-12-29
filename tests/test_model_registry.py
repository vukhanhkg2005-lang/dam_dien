import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

from src.highway import load_model
from src.model_registry import ROOT, digest, load_active, read_bundle, unpack
from src.risk import load_scores
from src.routes import Routes
from src.trips import Problem, Trips
from scripts.model_release import compare, drift, encode, main


class RegistryTests(unittest.TestCase):
    def setUp(self):
        (ROOT / ".local").mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=ROOT / ".local")
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.releases = self.folder / "releases"
        self.bundle = read_bundle(ROOT)

    def test_audit_and_calibration_must_match(self):
        self.assertIsNone(load_active(self.releases))
        self.assertEqual(unpack(self.bundle), (load_model(), load_scores()))
        for key in self.bundle:
            with self.subTest(key=key), self.assertRaises(ValueError):
                unpack({**self.bundle, key: "{}"})
        bad = json.loads(self.bundle["eval/risk_calibration.json"])
        bad["outer"][1] = bad["outer"][0]
        with self.assertRaises(ValueError):
            compare(self.bundle, {**self.bundle, "eval/risk_calibration.json": json.dumps(bad)})

    def test_paired_shadow_and_labelled_error(self):
        report = compare(self.bundle, self.bundle)
        self.assertEqual(report["paired_trips"], 61)
        self.assertEqual(report["windows"], 465)
        self.assertEqual(report["mae_delta"], 0)
        self.assertTrue(report["passed"])
        labels = json.loads(self.bundle["eval/risk_calibration.json"])["outer"]
        self.assertFalse(drift(self.bundle, labels)["alert"])
        self.assertTrue(drift(self.bundle, [dict(r, observed=r["observed"] + 10) for r in labels])["alert"])
        for invalid in (labels[:5], labels + labels, [dict(r, observed=float("nan")) for r in labels]):
            with self.assertRaises(ValueError):
                drift(self.bundle, invalid)

    def repack(self, model):
        # Keep audit links internally consistent when exercising checks beyond hashes.
        risk = json.loads(self.bundle["models/risk.json"])
        risk["model_sha256"] = digest(model.encode())
        audit = json.loads(self.bundle["eval/highway.json"])
        audit["model_sha256"] = risk["model_sha256"]
        report = json.loads(self.bundle["eval/risk_calibration.json"])
        report["risk_sha256"] = digest(encode(risk))
        return {"models/highway.json": model, "models/risk.json": encode(risk).decode(),
                "eval/highway.json": json.dumps(audit), "eval/risk_calibration.json": json.dumps(report)}

    def test_shadow_blocks_large_output_shift_even_with_valid_hashes(self):
        faulty = json.loads(self.bundle["models/highway.json"])
        faulty["intercept"] *= 2
        report = compare(self.bundle, self.repack(json.dumps(faulty)))
        self.assertGreater(report["max_relative_shift"], .10)
        self.assertFalse(report["passed"])

    def test_repackaging_changes_new_trip_version_and_keeps_old_budget(self):
        # A format-only re-export gives a new artifact ID without inventing coefficients.
        raw = encode(self.repack(self.bundle["models/highway.json"] + "\n"))
        self.releases.mkdir()
        (self.releases / (digest(raw) + ".json")).write_bytes(raw)
        (self.releases / "active.json").write_bytes(encode({"current": {"sha256": digest(raw)}}))
        trips = Trips(self.folder / "trips.sqlite3", Routes())
        body = dict(origin="start", destination="end", vehicle_id="vf5", soc=58, weather="dry", highway_kmh=115)
        old = trips.create("owner", body)
        trips.curve, trips.scores = load_active(self.releases)
        new = trips.create("owner", body)
        self.assertNotEqual(new["highway"]["version"], old["highway"]["version"])
        self.assertEqual(new["highway"]["version"], trips.curve.version)
        self.assertEqual(trips.get("owner", old["id"])["highway"], old["highway"])
        self.assertEqual(trips.vehicle_for(old), trips.vehicle_for(new))
        with self.assertRaises(Problem) as conflict:
            trips.compare_risk(old)
        self.assertEqual(conflict.exception.status, 503)

    @unittest.skipUnless(importlib.util.find_spec("mlflow"), "optional MLflow CLI")
    def test_real_registry_version_promotion_and_offline_rollback(self):
        args = ["--root", str(self.releases), "--tracking-uri", (self.folder / "mlruns").as_uri()]
        version = main(args + ["stage"])["version"]
        self.assertIsNone(load_active(self.releases))
        labels = self.folder / "labels.json"
        rows = json.loads(self.bundle["eval/risk_calibration.json"])["outer"]
        labels.write_text(json.dumps([dict(r, observed=r["observed"] * 2) for r in rows]), encoding="utf-8")
        self.assertTrue(main(args + ["drift", "--labels", str(labels)])["alert"])
        with self.assertRaisesRegex(ValueError, "drift"):
            main(args + ["promote", str(version)])
        self.assertIsNone(load_active(self.releases))
        labels.write_text(json.dumps(rows), encoding="utf-8")
        self.assertFalse(main(args + ["drift", "--labels", str(labels)])["alert"])
        approved = main(args + ["promote", str(version)])
        self.assertEqual(load_active(self.releases), unpack(self.bundle))
        self.assertEqual(approved["current"]["version"], str(version))
        path = self.releases / "active.json"
        before = path.read_bytes()
        with self.assertRaises(ValueError):
            main(args + ["promote", str(version)])
        self.assertEqual(path.read_bytes(), before)
        restored = main(args + ["rollback"])
        self.assertEqual(restored["current"]["version"], "shipped")
        self.assertEqual(load_active(self.releases), (load_model(), load_scores()))
        (self.releases / (restored["current"]["sha256"] + ".json")).write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "digest"):
            load_active(self.releases)
        path.write_text("{}", encoding="utf-8")
        with self.assertRaises(ValueError):
            load_active(self.releases)
