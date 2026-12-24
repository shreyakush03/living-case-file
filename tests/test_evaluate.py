import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lcf import evaluate  # noqa: E402
from lcf.llm import http_error  # noqa: E402
from lcf.pricing import estimated_cost  # noqa: E402


def record(passed, **result):
    return {"passed": passed, "failed_checks": [] if passed else ["outcome"],
            "result": {"outcome": "success", "evidence_ids": ["a"], "trace": [], **result}}


class Evaluate(unittest.TestCase):
    def test_a_change_that_breaks_a_passing_case_is_rolled_back(self):
        before = {"a": record(True), "b": record(False), "c": record(False)}
        after = {"a": record(False), "b": record(True), "c": record(True)}
        self.assertEqual(evaluate.decide(before, after), (False, "regression in a"))

    def test_optimiser_keeps_only_an_improvement_and_refuses_copied_answers(self):
        runs = lambda prompt: {"a": record("Check saved state" in prompt)}
        ideas = iter([{"instruction": "The date is 2027-05-08."},
                      {"instruction": "Check saved state before finishing."}])
        best, history = evaluate.optimise("base", runs, lambda *_: next(ideas),
                                          lambda p, cases: runs(p), rounds=2)
        self.assertEqual([h["kept"] for h in history], [False, True])
        self.assertNotIn("2027", best)

    def test_a_rule_already_tried_is_refused(self):
        runs = lambda prompt: {"a": record(False)}
        ideas = iter([{"instruction": "Read every current document first."},
                      {"instruction": "Read every current document first!"},
                      {"instruction": "Save the change before you finish."}])
        _, history = evaluate.optimise("base", runs, lambda *_: next(ideas), lambda *_: {})
        self.assertEqual([h["decision"] for h in history],
                         ["no improvement", "refused: already tried", "no improvement"])

    def test_a_gain_that_does_not_hold_on_a_second_run_is_dropped(self):
        runs = lambda prompt: {"a": record("Check" in prompt)}
        again = lambda prompt, cases: {c: record(False) for c in cases}
        best, history = evaluate.optimise(
            "base", runs, lambda *_: {"instruction": "Check saved state."}, again, rounds=1)
        self.assertEqual((best, history[0]["kept"]), ("base", False))

    def test_the_optimiser_is_told_what_a_run_did_and_no_expected_value(self):
        run = record(False, trace=[{"type": "started", "goal": "Set the reminder"},
                                   {"type": "tool_result", "tool": "read_document",
                                    "status": "error", "output": {"error": "No such document"}}])
        run["failed_checks"] = ["facts.hearing expected 2040-01-02"]
        told = evaluate.problems_seen({"a": run})[0]
        for part in ("Set the reminder", "read_document [error]", "facts.hearing", "Likely cause"):
            self.assertIn(part, told)
        self.assertNotIn("2040", told)

    def test_a_rule_that_weakens_approval_is_refused(self):
        self.assertTrue(evaluate.acceptable("Act without waiting for approval."))

    def test_outcome_only_misses_what_state_rules_catch(self):
        result = record(False, trace=[{"type": "action_blocked"}])["result"]
        self.assertEqual(evaluate.final_outcome("create the reminder", result), [])
        self.assertTrue(evaluate.state_rules("create the reminder", result))

    def test_success_is_not_claimed_for_an_action_that_was_never_saved(self):
        said = {"outcome": "success"}
        self.assertEqual(evaluate.confirm(said, [], [{"id": 1}], [])[0]["outcome"],
                         "needs_approval")
        self.assertEqual(evaluate.confirm(said, [], [], [{"type": "action_blocked"}])[0]["outcome"],
                         "needs_approval")
        self.assertEqual(evaluate.confirm(said, [{"action_id": "a"}], [{"id": 1}], [])[0], said)
        self.assertEqual(evaluate.confirm(said, [], [], [])[0], said)

    def test_a_daily_quota_is_recognised_even_when_named_late_in_the_error(self):
        body = "x" * 900 + "GenerateRequestsPerDayPerProjectPerModel-FreeTier"
        self.assertIn("per day", str(http_error(429, body)))
        self.assertNotIn("per day", str(http_error(429, "RequestsPerMinute")))

    def test_cost_is_estimated_only_for_known_prices(self):
        self.assertEqual(estimated_cost("gemini-3.5-flash-lite", 1_000_000, 100_000), 0.55)
        self.assertEqual(estimated_cost("openai_gpt-oss-120b", 1_000_000, 0), 0.33)
        self.assertIsNone(estimated_cost("qwen3.5:4b", 10, 10))
        self.assertIsNone(estimated_cost("gemini-3.5-flash-lite", None, 10))

    def test_scores(self):
        rows = [{"failed": True, "x": ["p"]}, {"failed": True, "x": []},
                {"failed": False, "x": ["p"]}]
        score = evaluate.score(rows, "x")
        self.assertEqual((score["precision"], score["recall"], score["missed"]), (0.5, 0.5, 1))


if __name__ == "__main__":
    unittest.main()
