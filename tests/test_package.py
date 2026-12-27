"""The evidence ZIP takes the runs and never a key. Everything here is invented."""
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from evals.package_evidence import package  # noqa: E402


class Package(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.write("results/benchmark/report.json", "{}")
        self.write("results_before_fix/task5/labels.csv", "run,failed")
        self.write("results/rate.json", "[]")
        self.write("VAIDH_Agentic_AI_Data_230/documents.jsonl", "data")

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def test_runs_go_in_and_data_stays_out(self):
        package(self.root, self.root / "e.zip")
        with zipfile.ZipFile(self.root / "e.zip") as archive:
            self.assertEqual(sorted(archive.namelist()), [
                "results/benchmark/report.json", "results_before_fix/task5/labels.csv"])

    def test_something_shaped_like_a_key_stops_it(self):
        self.write("results/leak.txt", "AIza" + "x" * 35)
        with self.assertRaises(ValueError):
            package(self.root, self.root / "e.zip")
        self.assertFalse((self.root / "e.zip").exists())


if __name__ == "__main__":
    unittest.main()
