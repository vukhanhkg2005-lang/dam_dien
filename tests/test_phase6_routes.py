from copy import deepcopy
from unittest import TestCase

from eval.phase6_routes import audit, cases
from src.planner import plan
from src.routes import Routes
from src.vehicles import VEHICLES


class IndependentReplay(TestCase):
    def test_matrix_is_distinct(self):
        ids = [key for key, _, _ in cases(Routes())]
        self.assertEqual(len(ids), 12000)
        self.assertEqual(len(ids), len(set(ids)))

    def test_forged_results_fail_even_when_flag_says_safe(self):
        route = Routes().select("start", "end")
        config = dict(start_id="start", soc=25, weather="dry", vehicle=VEHICLES["vf5"],
                      traffic=False, statuses={})
        result = plan(route, **config)
        self.assertEqual(audit(route, config, result), [])
        for key, value in (("charge_min", 1), ("departure_soc", 123)):
            fake = deepcopy(result)
            fake["stops"][0][key] = value
            self.assertTrue(audit(route, config, fake))
        station = result["stops"][0]["id"]
        self.assertTrue(audit(route, config | {"statuses": {station: "full"}}, result))
        self.assertTrue(audit(route, config, {"safe": False}))
        self.assertTrue(audit(route, config, {"safe": True, "legs": [], "stops": []}))
