"""The scorer's arithmetic, a whole benchmark run with a scripted model, and isolation."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from evals import research_benchmark as benchmark
from evals import research_evaluator as evaluator
from lcf.config import DATA_ROOT
from lcf.library import Library
from lcf.llm import Reply
from test_api import Model


def passage(document_id, start, end):
    return {"document_id": document_id, "source_version": "v", "start": start, "end": end,
            "source_kind": "judgment"}


class Arithmetic(unittest.TestCase):
    def test_accepting_wrong_claims_and_missing_right_ones_are_counted_apart(self):
        items = {"e1": {**passage("a", 0, 10), "source_kind": "court"},
                 "e2": {**passage("b", 0, 10), "source_kind": "court"}}
        checklist = {
            "required_findings": [{"id": "f1", "evidence_ids": ["e1"]},
                                  {"id": "f2", "evidence_ids": ["e2"]}],
            "checked_claims": [{"label": "supported", "evidence_ids": ["e1"]},
                               {"label": "unsupported", "evidence_ids": ["e2"]},
                               {"label": "unsupported", "evidence_ids": ["e2"]}],
            "citation_edges": [{"from": "a", "to": "b"}]}
        state = {"claims": [{"status": "supported", "passage": passage("a", 5, 8),
                             "checks": ["source", "version", "quotation"]},
                            {"status": "unsupported", "passage": None, "checks": ["source"]}],
                 "evidence": {"x": passage("a", 0, 20), "y": passage("c", 0, 5)}}
        usage = {"model_calls": 3, "failed_model_calls": 0, "input_tokens": 7,
                 "output_tokens": None}
        row = evaluator.measure(state, usage, {"addressed": ["f1", "zz"], "asserted": [2, 99]},
                                checklist, items)
        self.assertEqual(row["issue_coverage"], 0.5)
        self.assertEqual(row["evidence_coverage"], 0.5)
        self.assertEqual(row["claim_support"], 0.5)
        self.assertEqual(row["false_acceptance_count"], "1/2")
        self.assertEqual(row["false_rejection_count"], "1/1")
        self.assertEqual(row["citation_correct"], 0.5)
        self.assertEqual(row["version_correct"], 0.5)
        self.assertEqual(row["resource_precision"], 0.5)
        self.assertEqual(row["citation_links"], 0.0)
        self.assertIsNone(row["total_tokens"])
        self.assertIsNone(evaluator.ratio(0, 0))


class Isolation(unittest.TestCase):
    def test_the_investigation_code_never_names_the_reference_file(self):
        for path in (ROOT / "lcf").rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("research_evaluator", text, path.name)
            if "investigation" in path.parts:
                self.assertNotIn("reference_evidence", text, path.name)


class Scripted(Model):
    def generate(self, tools, messages, **kwargs):
        if tools[0]["name"] == "score":
            assert "unsupported" not in messages[0]["text"].split("Output to judge")[0]
            return Reply("", [{"id": "s", "name": "score",
                               "args": {"addressed": [], "asserted": []}}], None, 1, 1)
        return super().generate(tools, messages, **kwargs)


@unittest.skipUnless((DATA_ROOT / "research/reference_evidence.json").exists(),
                     "needs the assignment data")
class Benchmark(unittest.TestCase):
    def test_a_finished_run_is_scored_once_and_listed(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            library, model, root = Library(DATA_ROOT), Scripted(), Path(folder)
            row = benchmark.run_config("retrieve_verify", "R01", "plain", library, model,
                                       root=root)
            self.assertEqual(row["status"], "finished", row.get("error"))
            self.assertEqual(row["model_calls"], 3)

            class Silent:
                model = "scripted-test"

                def generate(self, *a, **k):
                    raise AssertionError("a finished run must not call the model again")

            self.assertEqual(benchmark.run_config("retrieve_verify", "R01", "plain", library,
                                                  Silent(), root=root), row)
            class Broken(Silent):
                def generate(self, *a, **k):
                    raise ValueError("broken")

            failed = benchmark.run_config("react", "R01", "plain", library, Broken(), root=root)
            self.assertEqual(failed["status"], "failed")
            listed = benchmark.summarise(model.model, root)["missing"]
            self.assertEqual([m["strategy"] for m in listed if m["status"] == "failed"], ["react"])
            test = benchmark.verifier_test(model.model, "R01", "plain", library, model, root)
            self.assertTrue(test["claims"])
            summary = benchmark.summarise(model.model, root)
            self.assertEqual((summary["finished"], summary["expected"]), (1, 16))
            self.assertTrue((root / model.model / "strategies.csv").exists())


if __name__ == "__main__":
    unittest.main()
