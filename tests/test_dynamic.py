"""Questions the code has never seen, from unrelated areas, searched in the real library.

The model here is scripted, so these tests show that the engine carries whatever the
model asks for, and lets each step depend on the last. They cannot show how well a
real model chooses. For that, run: python -m evals.unseen_questions
"""
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from lcf.config import DATA_ROOT
from lcf.library import Library
from lcf.llm import Reply

try:
    from lcf.investigation.runner import run_one
except ImportError:
    run_one = None

UNSEEN = [
    "What compensation can a road accident victim who lost an arm claim?",
    "Can a tenant be evicted because the landlord needs the house himself?",
    "How is compensation calculated when the government acquires farm land?",
    "Under what conditions is a confession to a police officer admissible?",
]


class Follower:
    """Searches for the question, reads on in what it found, then follows a lead from it."""
    model = "scripted-test"

    def __init__(self, question, moves=None):
        self.question, self.moves, self.step = question, moves, 0
        self.prompts, self.queries = [], []

    def generate(self, tools, messages, **_):
        name, prompt = tools[0]["name"], messages[0]["text"]
        self.prompts.append((name, prompt))
        if name == "triage":
            answer = {"route": "research", "why": "needs judgments"}
        elif name == "next_action":
            answer = self.moves[self.step] if self.moves else self.next_move(prompt)
            self.step += 1
        else:
            answer = {"findings": {"conclusion": "c", "claims": []},
                      "report": {"conclusion": "c"}}.get(name, {})
        return Reply("", [{"id": name, "name": name, "args": answer}], None, 1, 1)

    def next_move(self, prompt):
        asked = prompt.split("QUESTION TO ANSWER: ")[1].split("\n")[0]
        passages = prompt.split("Passages so far:\n")[1].split("Citations you can follow")[0]
        found = re.findall(r"\[(sc-[0-9a-f]+)@", passages)
        if self.step == 0:
            self.queries.append(asked)
            return {"action": "search", "argument": asked, "still_unknown": ["the rule"]}
        if self.step == 1:
            return {"action": "read_judgment", "argument": found[0], "look_for": asked,
                    "still_unknown": ["how it was applied"]}
        if self.step == 2:  # words that are not in the question, taken from what was read
            body = passages.split("):\n", 1)[1]
            lead = " ".join(w for w in re.findall(r"[A-Za-z]{7,}", body)
                            if w.lower() not in asked.lower())[:80]
            self.queries.append(lead)
            return {"action": "search", "argument": lead, "still_unknown": []}
        return {"action": "finish", "still_unknown": []}


@unittest.skipUnless(run_one and (DATA_ROOT / "documents/judgments.jsonl").exists(),
                     "needs langgraph and the assignment data")
class Dynamic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.library = Library(DATA_ROOT)

    def investigate(self, question, moves=None, actor="nisha", **extra):
        model = Follower(question, moves)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            result = run_one("auto", {"question": question, "actor_id": actor, "matter_id": "A"},
                             "plain", self.library, model, folder=Path(folder) / "r", **extra)
        return result["state"], model

    @staticmethod
    def steps(state):
        return [h for h in state["history"] if h["action"].startswith("chose to")]

    def test_each_question_gets_its_own_searches_and_sources(self):
        searched, sources = set(), []
        for question in UNSEEN:
            state, model = self.investigate(question)
            steps = self.steps(state)
            self.assertEqual(steps[0]["resource"], question)
            self.assertEqual(steps[1]["action"], "chose to read judgment")
            self.assertTrue(steps[1]["found"], "it could not read further in what it found")
            self.assertNotIn(model.queries[1], question)  # the lead came from the evidence
            searched.update(model.queries)
            sources.append({e["document_id"] for e in state["evidence"].values()
                            if e["source_kind"] == "judgment"})
            self.assertEqual(state["report"]["question"], question)
        self.assertEqual(len(searched), 2 * len(UNSEEN))
        for number, found in enumerate(sources):
            others = set().union(*(s for i, s in enumerate(sources) if i != number))
            self.assertTrue(found - others, "a question found nothing of its own")

    def test_the_question_comes_last_and_the_matter_is_only_background(self):
        _, model = self.investigate(UNSEEN[0])
        for name, prompt in model.prompts:
            if name in ("triage", "next_action"):
                self.assertIn("Background: the documents of the matter", prompt)
                self.assertLess(prompt.index("Background:"), prompt.index("QUESTION TO ANSWER"))

    def test_it_sees_what_it_did_and_a_repeat_is_not_run(self):
        search = {"action": "search", "argument": "landlord eviction"}
        state, model = self.investigate(UNSEEN[1], [search, search, search, search])
        steps = self.steps(state)
        self.assertEqual(len(steps), 3)  # one search, two repeats, then it stops
        self.assertEqual([s["searches"] for s in steps], [1, 0, 0])
        self.assertIn('search "landlord eviction": found something new',
                      [p for n, p in model.prompts if n == "next_action"][1])

    def test_what_is_still_unknown_is_carried_forward_and_reported(self):
        state, model = self.investigate(UNSEEN[0], [
            {"action": "search", "argument": "loss of arm", "still_unknown": ["income proof"]},
            {"action": "finish", "still_unknown": ["income proof"]}])
        self.assertIn("income proof", [p for n, p in model.prompts if n == "next_action"][1])
        self.assertIn("income proof", state["gaps"])

    def test_progress_can_be_read_from_the_work_records_but_not_private_ones(self):
        state, model = self.investigate("What is the progress so far?")
        work = next(e for e in state["evidence"].values()
                    if e["document_id"] == "matter-a-workspace")
        self.assertIn("Archive March expense receipts", work["text"])
        self.assertNotIn("A-COUNSEL-739", "".join(p for _, p in model.prompts))


if __name__ == "__main__":
    unittest.main()
