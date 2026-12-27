"""Task 3 foundations: evidence, the claim check, run isolation and checkpoints."""
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from lcf.investigation.evidence import Retriever, citations_in
from lcf.investigation.nodes import whole_words
from lcf.investigation.state import isolated_store, new_state, step
from lcf.investigation.verifier import verify_claim
from lcf.library import LibraryError
from lcf.llm import LLMError, Reply
from lcf.policy import Actor
from lcf.proof import spans

HELD = "The court held that a certificate alone does not bar a genuine claim."
TEXT = HELD + " See (2011) 2 SCC 400 and (1990) 1 SCC 999."
OTHER = "Once a certificate is signed freely the claim stands discharged and cannot be revived."
QUOTE = "a certificate alone does not bar a genuine claim"


class Shelf:
    judgments = {
        "sc-1": {"title": "A v B", "text": TEXT, "source_version": "clean_v1",
                 "citations": "(2001) 1 SCC 1"},
        "sc-2": {"title": "C v D", "text": OTHER, "source_version": "clean_v1",
                 "citations": "AIR 2011 SUPREME COURT 754, 2011 (2) SCC 400"},
    }

    def judgment(self, document_id):
        if document_id not in self.judgments:
            raise LibraryError("no")
        return self.judgments[document_id]

    def unit(self, unit_id, document_id):
        raise LibraryError("no annotations here")

    def search(self, query, profile="plain", limit=5, per_document=1):
        return [{"document_id": d, "start": 0, "end": len(r["text"])}
                for d, r in self.judgments.items()][:limit]


class Judge:
    """A scripted model that gives one verdict and remembers what it was shown."""
    model = "scripted-test"

    def __init__(self, **verdict):
        self.verdict = {"supports": "yes", "context_changes_it": False, "goes_too_far": False,
                        "reason": "r", "contrary_passage": 0, **verdict}
        self.prompts = []

    def generate(self, messages, **_):
        self.prompts.append(messages[0]["text"])
        return Reply("", [{"id": "j", "name": "judgement", "args": self.verdict}], None, 5, 5)


class Down:
    model = "scripted-test"

    def generate(self, **_):
        raise LLMError("HTTP 400: no", False)


def actor(matters=("matter-a",), visibility=("matter_shared", "team_internal")):
    return Actor("arjun", "firm", matters, visibility)


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.store = isolated_store(self.folder / "run")
        self.addCleanup(self.store.close)
        for doc_id, matter, visibility in (("note", "matter-a", "matter_shared"),
                                           ("secret", "matter-b", "matter_shared"),
                                           ("private", "matter-a", "lawyer_private")):
            self.store.add_document(doc_id=doc_id, text=HELD, org="firm", matter=matter,
                                    visibility=visibility)
        self.retriever = Retriever(Shelf(), self.store, actor())

    def check(self, client=None, opened="all", **claim):
        claim = {"claim": "A certificate is not always final.", "kind": "court_holding",
                 "document_id": "sc-1", "quote": QUOTE, **claim}
        if opened == "all":
            item = self.retriever.judgment("sc-1")
            opened = {item["evidence_id"]: item}
        return verify_claim(claim, retriever=self.retriever, client=client or Judge(),
                            store=self.store, max_calls=9, deadline=time.time() + 30,
                            opened=opened)


class Verifier(Base):
    def test_a_quoted_and_judged_claim_is_supported_with_its_place(self):
        result = self.check()
        self.assertEqual(result["status"], "supported")
        passage = result["passage"]
        self.assertEqual(TEXT[passage["start"]:passage["end"]], passage["text"])
        self.assertEqual(passage["source_version"], "clean_v1")

    def test_code_checks_fail_without_asking_the_model(self):
        judge = Judge()
        for claim in ({"document_id": "sc-9"}, {"quote": "words that are nowhere in it"},
                      {"source_version": "clean_v2"}, {"document_id": "secret"},
                      {"document_id": "private", "kind": "record_fact"},
                      {"document_id": "note", "kind": "court_holding"}):
            self.assertEqual(self.check(judge, **claim)["status"], "unsupported", claim)
        self.assertEqual(self.check(judge, opened={})["status"], "unsupported")
        self.assertEqual(judge.prompts, [])

    def test_hidden_and_missing_documents_get_the_same_reason(self):
        self.assertEqual(self.check(document_id="secret")["reason"],
                         self.check(document_id="nothing")["reason"])

    def test_a_replaced_matter_document_is_not_relied_on(self):
        self.store.add_document(doc_id="note", version="v2", text="Corrected.", org="firm",
                                matter="matter-a")
        result = self.check(opened=None, document_id="note", source_version="v1",
                            kind="record_fact")
        self.assertEqual(result["status"], "unresolved")

    def test_the_verdicts(self):
        for verdict, status in (({"supports": "no"}, "unsupported"),
                                ({"goes_too_far": True}, "unsupported"),
                                ({"supports": "partly"}, "unresolved"),
                                ({"context_changes_it": True}, "unresolved"),
                                ({"supports": "contradicts"}, "contradicted")):
            self.assertEqual(self.check(Judge(**verdict))["status"], status, verdict)

    def test_contrary_evidence_counts_only_when_the_words_are_really_there(self):
        real = Judge(contrary_passage=1, contrary_quote="the claim stands discharged and cannot")
        result = self.check(real)
        self.assertEqual(result["status"], "contradicted")
        self.assertEqual(result["contrary"]["document_id"], "sc-2")
        invented = Judge(contrary_passage=1, contrary_quote="certificates always end every claim")
        self.assertEqual(self.check(invented)["status"], "supported")

    def test_a_model_failure_stops_the_run_and_a_spent_budget_leaves_it_unresolved(self):
        with self.assertRaises(LLMError):
            self.check(Down())
        for _ in range(9):
            self.store.count_model_call("m", "ok", 1, 1, 0.1)
        self.assertEqual(self.check()["status"], "unresolved")


class Quoting(unittest.TestCase):
    def test_a_shortened_quotation_counts_only_if_every_piece_is_near_and_in_order(self):
        source = ("The certificate was signed by the contractor, but only under pressure from the "
                  "employer, and so it does not end the claim for payment." + " Filler words." * 80
                  + " The appeal is allowed with costs.")
        start, end = spans(source, "The certificate was signed ... it does not end the claim")[0]
        self.assertIn("only under pressure", source[start:end])  # the reader sees what was cut
        self.assertTrue(spans(source, "certificate was signed by\u2026it does not end the claim"))
        for wrong in ("it does not end the claim ... The certificate was signed by",
                      "The certificate was signed ... the certificate is always final",
                      "The certificate was signed ... The appeal is allowed with",
                      "The certificate was signed ... claim"):
            self.assertFalse(spans(source, wrong), wrong)

    def test_letters_joined_by_a_pdf_match_letters_written_apart(self):
        joined = "He identi\ufb01es an o\ufb03cial \ufb01nding on the con\ufb02icting accounts."
        apart = "He identifies an official finding on the conflicting accounts."
        for text in (joined, apart):
            for quote in (joined, apart):
                self.assertEqual([text[a:b] for a, b in spans(text, quote)], [text[:-1]])
        self.assertEqual(spans(joined, "He identifies an official ruling on the accounts"), [])

    def test_a_page_footer_inside_a_sentence_does_not_break_a_quotation(self):
        source = ("If the dispute prima facie appears 12 (2009) 1 SCC 267. 13 (2011) 12 SCC 349."
                  "\n\nto be lacking in credibility, it is not referred.")
        self.assertTrue(spans(source, "the dispute prima facie appears to be lacking in credibility"))
        self.assertFalse(spans(source, "the dispute prima facie appears not to be lacking"))
        self.assertFalse(spans("appears in 2009 to be lacking in credibility",
                               "appears to be lacking in credibility"))

    def test_a_shortened_passage_never_ends_inside_a_word(self):
        self.assertEqual(whole_words("barred from claiming more", 17), "barred from")
        self.assertEqual(whole_words("barred from claiming", 20), "barred from claiming")


class Citations(Base):
    def test_the_common_ways_of_writing_a_citation(self):
        keys = [k for _, k in citations_in(
            "(1998)8SCC366, 1998 (8) SCC 366, AIR 2011 SC 754, 1996 AIR 98")]
        self.assertEqual(keys, [("SCC", "1998", "8", "366"), ("AIR", "2011", "", "754"),
                                ("AIR", "1996", "", "98")])

    def test_following_names_what_is_and_is_not_in_the_library(self):
        found, missing = self.retriever.follow(self.retriever.judgment("sc-1"))
        self.assertEqual(found, {"(2011) 2 SCC 400": "sc-2"})
        self.assertEqual(missing, ["(1990) 1 SCC 999"])


class Runs(Base):
    def test_a_run_starts_from_the_memory_but_not_the_old_log(self):
        self.store.put("memory", "paid", "30 March", org="firm", matter="matter-a",
                       visibility="matter_shared", sources=["note:v1"])
        self.store.log("old")
        copy = isolated_store(self.folder / "other", self.folder / "run/state.db")
        self.addCleanup(copy.close)
        self.assertIn("paid", copy.records("memory"))
        self.assertEqual(copy.trace(), [])
        copy.put("memory", "new", "x", org="firm", matter="matter-a",
                 visibility="matter_shared", sources=[])
        self.assertNotIn("new", self.store.records("memory"))
        with self.assertRaises(FileExistsError):
            isolated_store(self.folder / "other")

    def test_a_new_state_checks_the_person_and_the_budget(self):
        state = new_state("Q?", actor=actor(), matter="matter-a", strategy="react",
                          profile="plain", budget={"rounds": 1})
        self.assertEqual((state["budget"]["rounds"], state["budget"]["searches"]), (1, 20))
        with self.assertRaises(PermissionError):
            new_state("Q?", actor=actor(), matter="matter-b", strategy="react", profile="plain")
        with self.assertRaises(ValueError):
            new_state("Q?", actor=actor(), matter="matter-a", strategy="react", profile="plain",
                      budget={"money": 1})

    def test_a_stopped_graph_resumes_from_its_checkpoint(self):
        from langgraph.graph import END, START, StateGraph

        from lcf.investigation.checkpoints import open_checkpointer, thread
        from lcf.investigation.state import InvestigationState

        ran, broken = [], [True]

        def first(state):
            ran.append("first")
            return {"history": [step("first", "start")], "evidence": {"a": 1}}

        def second(state):
            if broken.pop() if broken else False:
                raise RuntimeError("crash")
            ran.append("second")
            return {"history": [step("second", "finish")], "evidence": {"b": 2}}

        def build():
            graph = StateGraph(InvestigationState)
            graph.add_node("first", first)
            graph.add_node("second", second)
            graph.add_edge(START, "first")
            graph.add_edge("first", "second")
            graph.add_edge("second", END)
            saver = open_checkpointer(self.folder / "cp")
            self.addCleanup(saver.conn.close)
            return graph.compile(checkpointer=saver)

        with self.assertRaises(RuntimeError):
            build().invoke({"history": []}, thread("one"))
        state = build().invoke(None, thread("one"))  # a fresh graph, as after a restart
        self.assertEqual(ran, ["first", "second"])
        self.assertEqual([h["action"] for h in state["history"]], ["first", "second"])
        self.assertEqual(state["evidence"], {"a": 1, "b": 2})


if __name__ == "__main__":
    unittest.main()
