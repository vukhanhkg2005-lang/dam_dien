import unittest

from scripts.energy_v2.windows import Reject, measure, runs


def signals(t):
    n = len(t)
    return dict(t=t, kmh=[90.] * n, volts=[360.] * n, amps=[-50.] * n,
                power=[-18000.] * n, ambient=[26.] * n, odometer=[100 + int(s / 40) for s in t])


class WindowTest(unittest.TestCase):
    def test_integrate_irregular_and_check_units(self):
        t = list(range(61))
        t[1] = 0.9
        data = signals(t)
        data["amps"][2] = -100.
        data["power"][2] = -36000.
        row = measure(data, 1)
        self.assertAlmostEqual(row["distance_km"], 1.5)
        self.assertAlmostEqual(row["net_kwh"], (60 + 1.05) * 18 / 3600)
        self.assertAlmostEqual(row["kwh_100km"], row["net_kwh"] * 100 / 1.5, places=4)
        self.assertGreater(row["discharge_a"], 0)
        self.assertEqual(row["regen_kwh"], 0)
        fast = measure(signals([i / 10 for i in range(601)]), 10)
        self.assertEqual((fast["net_kwh"], fast["kwh_100km"]), (0.3, 20.))

    def test_regen_and_unknown_are_not_clipped_to_zero(self):
        d = signals(range(61))
        d.update(amps=[50] * 61, power=[18000] * 61)
        d["ambient"][0] = float("nan")
        r = measure(d, 1)
        self.assertEqual((r["net_kwh"], r["regen_kwh"]), (-0.3, 0.3))
        for key in ("ambient_c", "battery_c", "soc_start_pct", "humidity_pct", "payload_kg"):
            self.assertIsNone(r[key])

    def test_missing_duplicate_gap_and_trip_boundaries(self):
        base = list(range(61))
        for t in (base[:23] + base[24:], base[:23] + base[22:], base[:30] + [28] + base[31:]):
            with self.assertRaises(Reject):
                measure(signals(t), 1)
        # Two adjacent trips must never share a window.
        self.assertEqual([i for trip in (base[:31], base[31:]) for i in runs(trip, [True]*len(trip))], [])
        self.assertEqual(list(runs(range(121), [True]*121)), [0, 60])
        self.assertEqual(list(runs(range(121), [True]*60 + [False] + [True]*60)), [])
        self.assertEqual(list(runs([*range(40), *range(41, 102)], [True]*101)), [40])

    def test_only_driving_and_plausible_power_and_distance(self):
        for mode in ("charging", "parking", "idle"):
            with self.assertRaisesRegex(Reject, "mode"):
                measure(signals(range(61)), 1, mode)
        for key, value, reason in (("power", 18000., "power"), ("odometer", 117, "odometer"),
                                   ("kmh", 0, "motion"), ("amps", float("nan"), "missing"),
                                   ("volts", 600, "electrical")):
            d = signals(range(61))
            d[key][-1] = value
            with self.subTest(key=key), self.assertRaisesRegex(Reject, reason):
                measure(d, 1)
