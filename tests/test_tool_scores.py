"""Task 1 resource selection and errors, from an invented trace."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from evals.patterns_eval import tool_scores  # noqa: E402


class ToolScores(unittest.TestCase):
    def test_selection_and_errors_are_counted_from_the_trace(self):
        trace = [
            {"type": "plan", "steps": [{"tools": ["read_document", "weather_lookup"]}]},
            {"type": "tool_call", "tool": "read_document"},
            {"type": "tool_call", "tool": "weather_lookup"},
            {"type": "tool_result", "tool": "weather_lookup", "status": "error"},
            {"type": "tool_call", "tool": "submit_result"},
            {"type": "postponed", "steps": ["later"]},
            {"type": "step_finished", "status": "blocked"}]
        self.assertEqual(tool_scores("brief", trace), {
            "useful_chosen": 1, "tools_chosen": 2, "needed_found": 1, "needed": 3,
            "planning_errors": 3, "execution_errors": 2})

    def test_one_agent_has_no_plan_to_be_wrong(self):
        scores = tool_scores("lookup", [{"type": "tool_call", "tool": "read_document"}])
        self.assertEqual((scores["planning_errors"], scores["needed_found"]), ("", 1))


if __name__ == "__main__":
    unittest.main()
