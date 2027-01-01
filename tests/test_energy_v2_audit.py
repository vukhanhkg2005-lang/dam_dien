import unittest

from scripts.energy_v2.audit import coverage, membership, verify_partitions, csv_bytes, decode, profiles
from scripts.energy_v2.release import check, locked


def sample(i):
    return dict(source="rwth", vehicle_id=f"rwth-{i}", trip_id=f"rwth-trip-{i}", family="Smart",
                start_s=0, duration_s=60, distance_km=1.7, kmh=102., ambient_c=25., kwh_100km=14.)


class AuditTest(unittest.TestCase):
    def test_frozen_release_rebuilds_all_reports_without_raw_download(self):
        raw = check()
        self.assertEqual(csv_bytes(decode(raw)), raw)
        with self.assertRaises(ValueError):
            locked(raw[:-1])

    def test_profiles_never_impute_missing_minutes(self):
        rows = [sample(1) | dict(split="train", start_s=t, odometer_delta_km=2) for t in (0, 60, 180)]
        parts = profiles(rows + [rows[0] | {"trip_id": "second"}])
        self.assertEqual(sorted(r["duration_s"] for r in parts), [60, 60, 120])
        self.assertAlmostEqual(max(p["distance_km"] for p in parts), 3.4)

    def test_closed_thresholds_and_unknown_temperature(self):
        rows = [sample(i) | {"ambient_c": c} for i, c in enumerate([25., 25.001, 30., None])]
        rows.append(rows[2] | {"start_s": 60})
        stats = coverage(rows)
        self.assertEqual(stats["ge100"]["windows"], 5)
        self.assertEqual(stats["ge100_gt25"], dict(windows=3, trips=2, vehicles=2))
        self.assertEqual(stats["ge100_ge30"], dict(windows=2, trips=1, vehicles=1))
        self.assertEqual(coverage([sample(1) | {"kmh": 100}])["ge100"]["windows"], 1)

    def test_trip_vehicle_and_time_leakage(self):
        a = sample(1) | {"split": "train"}
        for b in [a, a | {"start_s": 59}, a | {"split": "final", "start_s": 60},
                  a | {"split": "calibration", "trip_id": "another"},
                  a | {"vehicle_id": "other", "start_s": 60}]:
            with self.assertRaises(ValueError):
                verify_partitions([a, b])

    def test_reproducible_vehicle_groups_and_null_roundtrip(self):
        rows = [sample(i) for i in range(9)]
        rows += [sample(10) | dict(source="bmw", vehicle_id="bmw-x", ambient_c=None)]
        forward = membership(rows)
        self.assertEqual(forward, membership(rows[::-1]))
        self.assertEqual(forward["bmw-x"], "external")
        for r in rows:
            r["split"] = forward[r["vehicle_id"]]
        verify_partitions(rows)
        self.assertEqual(csv_bytes(rows), csv_bytes(rows[::-1]))
        self.assertEqual(len([r for r in decode(csv_bytes(rows)) if r["ambient_c"] is None]), 1)
