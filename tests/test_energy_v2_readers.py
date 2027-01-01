import importlib.util
import unittest
from collections import Counter

from scripts.energy_v2.readers import baseline, intervals, vehicle_windows


def record(trip, start="1970-01-01 00:00:00", duration=120):
    return dict(trip_id=trip, starttime=start, duration_seconds=duration, odometer_start=100)


class BoundaryTest(unittest.TestCase):
    def test_original_snapshot_is_pinned(self):
        rows = baseline()
        self.assertEqual(len(rows), 465)
        self.assertEqual(len({r["trip_id"] for r in rows}), 61)

    def test_both_sides_of_duplicate_and_overlap_are_excluded(self):
        for other in (record(2, "1970-01-01 00:01:59"), record(1, "1970-01-01 00:03:00")):
            counts = Counter()
            self.assertEqual(list(intervals([record(1), other], counts)), [])
            self.assertEqual(counts["reject_trip_overlap_or_duplicate"], 2)

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "offline energy dependency")
    def test_clock_alignment_trip_membership_and_no_raw_time_in_export(self):
        import numpy as np

        def read(times, speed=90):
            n = len(times)
            data = dict(time_num=719529 + times/86400, kmh=np.full(n, speed),
                        volts=np.full(n, 330.), amps=np.full(n, -45.),
                        odometer=100 + times//40)
            audit, rows = Counter(), []
            vehicle_windows(data, "Smart-2", [record(4)], audit, rows)
            return audit, rows
        _, rows = read(np.arange(180))
        self.assertEqual([r["start_s"] for r in rows], [0, 60])
        self.assertFalse({"time_num", "starttime", "vehicle"} & rows[0].keys())
        self.assertNotIn("Smart-2", str(rows))
        self.assertEqual(read(np.delete(np.arange(121), 60))[1], [])
        counts, rows = read(np.insert(np.arange(121), 60, 60))
        self.assertEqual((counts["duplicate_samples"], rows), (2, []))
        self.assertEqual(read(np.arange(121), 130)[0]["reject_window_above_nominal_mean"], 2)
        with self.assertRaises(ValueError):
            read(np.arange(120, -1, -1))
