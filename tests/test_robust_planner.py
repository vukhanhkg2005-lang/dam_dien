import unittest

from src import risk
from src.agent.safety import validate_plan
from src.planner import plan
from src.routes import Routes
from src.vehicles import VEHICLES


class RobustPlannerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.route = Routes().select("start", "end")
        cls.scores = risk.load_scores()
        cls.car = VEHICLES["vf5"]

    def test_existing_minutes_fail_some_draws_and_more_reserve_protects_them(self):
        record = []
        for mode in ("fast", "balanced", "cautious"):
            policy = risk.policy(mode, self.scores)
            chosen = plan(self.route, vehicle=self.car, soc=58, budget_bp=risk.margin(policy))
            self.assertTrue(chosen["safe"])
            trial = risk.replay(self.route, self.car, 58, "dry", False, chosen, self.scores)
            self.assertEqual(trial["trials"], 61)
            self.assertEqual(trial["breaches"], trial["before_charge"] + trial["after_charge"])
            record.append((chosen["total_min"], trial["breaches"]))
            self.assertEqual(risk.replay(self.route, self.car, 58, "dry", False,
                                         chosen, [risk.margin(policy)])["breaches"], 0)
        self.assertLess(record[0][0], record[-1][0])
        self.assertGreater(record[0][1], record[-1][1])

    def test_reject_fast_schedule_with_stronger_policy_and_reject_underbudget(self):
        trip = dict(checkpoint="start", weather="dry", traffic=False, statuses={}, feed_available=True,
                    soc=58, risk=risk.policy("balanced", self.scores))
        original = plan(self.route, vehicle=self.car)
        self.assertIsNotNone(validate_plan(self.route, self.car, trip, original))
        for factor in (0, True, None, 10799, 50001, 11500.0):
            with self.assertRaises(ValueError):
                plan(self.route, vehicle=self.car, budget_bp=factor)

    def test_first_leg_exposure_cannot_be_fixed_by_extra_minutes_later(self):
        case = plan(self.route, vehicle=self.car, soc=58)
        replay = risk.replay(self.route, self.car, 58, "dry", False, case, [10800, 15000])
        self.assertEqual(replay["before_charge"], 1)
        self.assertEqual(replay["after_charge"], 0)
        more = plan(self.route, vehicle=self.car, soc=58, budget_bp=15000)
        self.assertNotEqual(case["stops"][0]["id"], more["stops"][0]["id"])
        self.assertFalse(plan(self.route, vehicle=self.car, soc=10, budget_bp=15000)["safe"])
