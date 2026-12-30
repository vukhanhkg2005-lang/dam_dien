from unittest import TestCase
from eval.phase6_dialogue import grade, fact_check


class Grading(TestCase):
    def test_extra_numbers_empty_answers_or_false_station_fail(self):
        target = fact_check(["Tới A"], [("phút", 14), ("%", 40)])
        self.assertTrue(target("Tới A sau 14 phút, pin còn 40%."))
        for answer in ("", "Tới B sau 14 phút, pin còn 40%.", "Tới A sau 14 phút, pin còn 40.5%.",
                       "Tới A sau 14 phút, pin còn 40%. Sạc thêm 15 phút."):
            self.assertFalse(target(answer))

    def test_wrong_tool_order_errors_and_arguments_count(self):
        want = [("simulate_charge", {"minutes":14}), ("search_nearby_places", {"minutes":14})]
        calls = [(n, "success") for n, _ in want]
        self.assertTrue(grade(want, want, [calls]))
        self.assertFalse(grade(want, want[::-1], [calls]))
        self.assertFalse(grade(want, want[:-1]+[(want[-1][0], {"minutes":13})], [calls]))
        self.assertFalse(grade(want, want, [[(calls[0][0], "error"), calls[1]]]))
