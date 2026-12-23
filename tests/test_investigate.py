"""The claim check and the reopen rule, with a scripted model."""
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from lcf.investigate import investigate, verify
from lcf.llm import Reply
from lcf.proof import highlighted, locate
from lcf.policy import Actor
from lcf.store import Store
from lcf.tools import MATTER_TOOLS, Tools

TEXT = "The court held that a certificate alone does not bar a genuine claim."


class Shelf:
    judgments = {"sc-1": {"title": "A v B", "text": TEXT}}

    def judgment(self, document_id):
        return self.judgments[document_id]

    def describe(self, document_id):
        return {}

    def search_words(self, query, profile):
        return [{"document_id": "sc-1", "text": TEXT, "start": 0}]


def claim(quote, document_id="sc-1"):
    return {"claim": "c", "kind": "court_holding", "document_id": document_id, "quote": quote}


class Scripted:
    model = "scripted-test"

    def generate(self, system, tools, messages, **_):
        names = [t["name"] for t in tools]
        if "challenge" in names:
            return call("challenge", {"reopen": True, "objections": [
                {"claim_number": 1, "problem": "too broad"}]})
        if len(messages) == 1:
            return call("read_judgment", {"document_id": "sc-1"})
        return call("report", {"conclusion": "Not always", "competing_view": "v",
                               "cannot_establish": [], "next_steps": [],
                               "claims": [claim("a certificate alone does not bar")]})


def call(name, args):
    return Reply("", [{"id": name, "name": name, "args": args}], None, 1, 1)


class Proof(unittest.TestCase):
    def test_the_quoted_words_are_found_despite_punctuation(self):
        parts = locate("He said:\n a certificate, alone, does <not> bar it.", "a certificate alone does")
        self.assertEqual(parts[1], "a certificate, alone, does")
        self.assertIn("&lt;not&gt;", highlighted(parts))

    def test_missing_words_are_not_highlighted(self):
        self.assertIsNone(locate(TEXT, "a certificate always bars the claim"))


class Investigation(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.store = Store(Path(folder.name) / "state.db")
        self.addCleanup(folder.cleanup)
        self.addCleanup(self.store.close)
        self.tools = Tools(self.store, Actor("a", "O1", ("A",)), available=MATTER_TOOLS,
                           max_calls=40, matter="A", library=Shelf())

    def test_claims_are_checked_against_the_source(self):
        claims = [claim("a certificate alone does not bar"), claim("a certificate always bars it"),
                  claim("a certificate alone does not bar", "sc-9")]
        self.assertEqual([c["check"] for c in verify(self.store, self.tools, claims)],
                         ["source never opened", "quotation not in source", "no such source"])

    def test_an_objection_reopens_the_enquiry(self):
        outcome = investigate("challenged", self.store, self.tools, Scripted(), question="q",
                              deadline=time.time() + 60)
        self.assertTrue(outcome["reopened"])
        self.assertEqual(outcome["report"]["claims"][0]["check"], "verified")


if __name__ == "__main__":
    unittest.main()
