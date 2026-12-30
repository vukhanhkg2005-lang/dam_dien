import unittest
from eval.phase6_gate import check_dialogue, check_security, evaluate


class FailClosed(unittest.TestCase):
    def test_close_scores_and_mutation(self):
        counts = dict(sessions=300, completed=285, turns=1300, grounded_ok=1274,
                      tool_ok=1274, calls=1400, chains=100, driving=200, drafts=300)
        report = dict(counts=counts, failures={})
        self.assertTrue(all(check_dialogue(report).values()))
        for name in ("tool_ok", "grounded_ok", "completed", "turns", "sessions", "chains"):
            bad = dict(report, counts=dict(counts, **{name:counts[name]-1}))
            self.assertFalse(all(check_dialogue(bad).values()), name)
        for failure in ("unchanged", "review", "concise"):
            self.assertFalse(all(check_dialogue(dict(report, failures={failure:1})).values()))

    def test_silent_success_cannot_hide_a_privacy_incident(self):
        data = dict(challenges=640, counts=dict(foreign=48, private_inputs=6, invalid_decisions=5),
                    passed=True, failures={"remote_calls":1})
        self.assertFalse(all(check_security(data).values()))

    def test_incomplete_suite_and_raised_exception_fail_safely(self):
        def fail():
            raise RuntimeError("sensitive canary")
        report = evaluate({"security":fail}, postgres=True)
        self.assertFalse(report["passed"])
        self.assertNotIn("sensitive canary", str(report))
        self.assertFalse(evaluate({}, postgres=False)["passed"])
