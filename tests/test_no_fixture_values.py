"""The running code names no person, document, request or party from the supplied data.

The names are read from the data itself, so a new fixture is covered without editing this.
"""
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lcf.config import DATA_ROOT  # noqa: E402
from lcf.library import read_jsonl  # noqa: E402

STORY = DATA_ROOT / "story"
RUNNING = [*ROOT.glob("*.py"), *(ROOT / "lcf").rglob("*.py"), *(ROOT / "api").glob("*.py"),
           *(ROOT / "ui").glob("*.py"), *(ROOT / "prompts").glob("*.txt")]


@unittest.skipUnless((STORY / "characters.json").exists(), "story data not present")
class NoFixtureValues(unittest.TestCase):
    def fixture_words(self):
        people = json.loads((STORY / "characters.json").read_text(encoding="utf-8"))["characters"]
        documents = read_jsonl(STORY / "documents.jsonl")
        quoted = {p["actor_id"] for p in people} | {p["matter"] for p in people} | {
            p["org"] for p in people}
        words = {p["name"] for p in people} | {d["document_id"] for d in documents}
        words |= {r["request_id"] for r in read_jsonl(STORY / "requests.jsonl")}
        words |= {c["id"] for c in json.loads(
            (DATA_ROOT / "common/cases.json").read_text(encoding="utf-8"))}
        for question in read_jsonl(DATA_ROOT / "research/questions.jsonl"):
            words |= {question["question_id"], *question["seed_document_ids"]}
        parties = re.findall(r"\b(\w+) (?:Components|Assemblies|Trading|Devices)\b",
                             " ".join(d["text"] for d in documents))
        return quoted, words | {p for p in parties if p[0].isupper() and p.lower() != p}

    def test_no_fixture_value_is_written_into_the_code(self):
        quoted, words = self.fixture_words()
        self.assertGreater(len(words), 30)
        pattern = re.compile(
            r"[\"'](?:%s)[\"']" % "|".join(map(re.escape, sorted(quoted)))
            + r"|(?<![\w-])(?:%s)(?![\w-])" % "|".join(map(re.escape, sorted(words))))
        found = [f"{path.relative_to(ROOT)}:{number}: {hit[0]}" for path in RUNNING
                 for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
                 for hit in pattern.finditer(line)]
        self.assertEqual(found, [])

    def test_no_answer_file_is_named_in_the_running_code(self):
        for path in RUNNING:
            text = path.read_text(encoding="utf-8")
            self.assertNotRegex(text, r"[\"'][^\"'\n]*(?:expected\.json|reference_evidence)",
                                path.name)


if __name__ == "__main__":
    unittest.main()
