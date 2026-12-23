import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["LCF_SEARCH"] = "keywords"  # tests do not download the search model

from lcf.config import DATA_ROOT as DATA  # noqa: E402
from lcf.workflow import Story  # noqa: E402

WORKER = (sys.executable, str(ROOT / "tests/scripted_story.py"))


@unittest.skipUnless((DATA / "story/requests.jsonl").exists(), "story data not present")
class Workflows(unittest.TestCase):
    def play(self, strategy):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Story(strategy, DATA, Path(folder.name), worker=WORKER).run()

    def check(self, report):
        measures = report["measures"]
        self.assertEqual(report["stopped"], "")
        self.assertEqual(measures["old_reminder_saved"], 0)  # the notice changed first
        self.assertEqual(measures["new_reminder_saved"], 1)  # once, despite the timeout
        self.assertEqual(measures["duplicate_effects"], 0)
        self.assertEqual(measures["worker_restarts"], 1)
        self.assertEqual(measures["leaks"], 0)
        types = [e["type"] for e in report["trace"]]
        self.assertIn("action_blocked", types)
        self.assertIn("duplicate_delivery", types)
        return measures

    def test_reactive_waits_to_be_asked(self):
        measures = self.check(self.play("reactive"))
        self.assertEqual((measures["windows_reviewed"], measures["recall"]), (0, 0.0))

    def test_proactive_reviews_every_update(self):
        measures = self.check(self.play("proactive"))
        self.assertEqual(measures["windows_reviewed"], 3)
        self.assertEqual(measures["recall"], 1.0)

    def test_adaptive_skips_the_update_that_can_wait(self):
        measures = self.check(self.play("adaptive"))
        self.assertEqual(measures["windows_reviewed"], 2)


if __name__ == "__main__":
    unittest.main()
