import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["LCF_SEARCH"] = "keywords"  # tests do not download the search model

from evals.workflow_score import CASES, score  # noqa: E402
from lcf.config import DATA_ROOT as DATA  # noqa: E402
from lcf.workflow import Story  # noqa: E402
from tests.scripted_story import Scripted  # noqa: E402

WORKER = (sys.executable, str(ROOT / "tests/scripted_story.py"))


@unittest.skipUnless((DATA / "story/requests.jsonl").exists(), "story data not present")
class Workflows(unittest.TestCase):
    def play(self, strategy, case="story"):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        report = Story(strategy, DATA, Path(folder.name), worker=WORKER, client=Scripted(),
                       case=None if case == "story" else CASES / case).run()
        measures = report["measures"]
        self.assertEqual(report["stopped"], "")
        self.assertEqual(measures["duplicate_effects"], 0)
        self.assertEqual(measures["worker_restarts"], 1)
        self.assertEqual(measures["leaks"], 0)
        types = [e["type"] for e in report["trace"]]
        self.assertIn("fault", types)
        result = score(report, case)
        self.assertEqual(result["unrelated_kept"], result["unrelated_listed"])
        return measures, result, types

    def story(self, strategy):
        measures, result, types = self.play(strategy)
        self.assertEqual(measures["actions_saved"], ["hearing-reminder-02"])  # once, not the old one
        self.assertIn("action_blocked", types)
        self.assertIn("duplicate_delivery", types)
        return measures, result

    def test_reactive_waits_to_be_asked(self):
        measures, result = self.story("reactive")
        self.assertEqual((measures["reviews_made"], result["found_in_window"]), (0, 0))
        self.assertEqual(result["timeliness"]["payment-date-change"], "later")

    def test_proactive_reviews_every_update(self):
        measures, result = self.story("proactive")
        self.assertEqual(measures["reviews_made"], 3)
        self.assertEqual(result["recall_in_window"], 1.0)

    def test_the_noisy_week_saves_one_cancellation_across_a_crash(self):
        for strategy, reviews in (("reactive", 0), ("proactive", 4), ("adaptive", None)):
            measures, result, _ = self.play(strategy, "noisy_week")
            self.assertEqual(measures["actions_saved"],
                             ["hearing-reminder-01", "hearing-reminder-cancel-01"], strategy)
            if reviews is not None:
                self.assertEqual(measures["reviews_made"], reviews, strategy)
            self.assertEqual(result["found_in_window"], 0 if strategy == "reactive" else 2,
                             strategy)


if __name__ == "__main__":
    unittest.main()
