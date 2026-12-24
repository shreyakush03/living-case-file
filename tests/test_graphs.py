"""The four strategies on a small invented library, with a scripted model."""
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from lcf.investigation.evidence import Retriever
from lcf.investigation.graphs import STRATEGIES, run
from lcf.investigation.nodes import Deps
from lcf.investigation.state import isolated_store, new_state
from lcf.llm import LLMError, Reply
from test_investigation import QUOTE, Shelf, actor


class Model:
    """Answers each structured request. The first claim is contradicted until revised."""
    model = "scripted-test"

    def __init__(self, contradicted_checks=0, fail_once_on=None, reopen=False):
        self.contradicted = contradicted_checks
        self.fail_once_on, self.reopen = fail_once_on, reopen
        self.asked, self.actions = [], 0

    def generate(self, tools, messages, **_):
        name, prompt = tools[0]["name"], messages[0]["text"]
        if name == self.fail_once_on:
            self.fail_once_on = None
            raise LLMError("HTTP 429: per day", False)
        self.asked.append(name)
        answer = getattr(self, name)(prompt)
        return Reply("", [{"id": name, "name": name, "args": answer}], None, 10, 5)

    def issues(self, _):
        return {"legal_issues": ["Is a certificate final?"], "factual_issues": ["Was it free?"]}

    def plan(self, _):
        return {"enquiries": [
            {"issue": "finality", "query": "certificate claim", "resource": "judgments", "why": "a"},
            {"issue": "record", "query": "certificate", "resource": "matter_documents", "why": "b"}]}

    def findings(self, prompt):
        evidence_id = next(w for w in prompt.split() if w.startswith("[sc-1@")).strip("[]")
        claim = "Narrowed claim" if "earlier claims" in prompt else "A certificate is not final"
        return {"conclusion": claim, "competing_view": "v", "missing_facts": ["who signed"],
                "claims": [{"claim": claim, "kind": "court_holding", "evidence_id": evidence_id,
                            "quote": QUOTE}]}

    def judgement(self, _):
        supports = "contradicts" if self.contradicted > 0 else "yes"
        self.contradicted -= 1
        return {"supports": supports, "context_changes_it": False, "goes_too_far": False,
                "reason": "r", "contrary_passage": 0}

    def next_action(self, _):
        self.actions += 1
        action = "search" if self.actions == 1 else "finish"
        return {"action": action, "argument": "certificate claim", "issue": "i", "why": "w"}

    def enquiries(self, _):
        return {"queries": ["claim discharged"]}

    def challenge(self, _):
        reopen, self.reopen = self.reopen, False
        return {"objections": [{"claim_number": 1, "problem": "too broad", "evidence_id": "x",
                                "quote": "invented words that are nowhere"}] if reopen else [],
                "search_again": ["discharged voluntarily"] if reopen else [], "reopen": reopen}

    def report(self, _):
        return {"conclusion": "Not always final", "next_steps": ["get the certificate"]}


class Graphs(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def start(self, strategy, model, *, name="run", resume=False, human=False, memory=False,
              answer=None, **budget):
        if resume or answer is not None:
            from lcf.store import Store
            store = Store(self.folder / name / "state.db")
        else:
            store = isolated_store(self.folder / name)
            store.add_document(doc_id="note", text="The certificate was signed.", org="firm",
                               matter="matter-a")
        self.addCleanup(store.close)
        retriever = Retriever(Shelf(), store, actor())
        state = new_state("Is a certificate final?", actor=actor(), matter="matter-a",
                          strategy=strategy, profile="plain", budget=budget or None,
                          investigation_id=name)
        deps = Deps(store, retriever, model, time.time() + 60, challenger=retriever,
                    human_review=human, update_memory=memory)
        result = run(strategy, state, deps, self.folder / name, answer=answer)
        return result, store

    def actions(self, result):
        return [h["action"] for h in result["state"]["history"]]

    def test_the_single_search_leaves_out_the_matter_text(self):
        searched = []

        class Watching(Shelf):
            def search(self, query, *args, **kwargs):
                searched.append(query)
                return super().search(query, *args, **kwargs)

        store = isolated_store(self.folder / "q")
        self.addCleanup(store.close)
        retriever = Retriever(Watching(), store, actor())
        state = new_state("Is a certificate final?\n\nMatter documents:\nSYNTHETIC petition",
                          actor=actor(), matter="matter-a", strategy="retrieve_verify",
                          profile="plain", investigation_id="q")
        deps = Deps(store, retriever, Model(), time.time() + 60, update_memory=False)
        run("retrieve_verify", state, deps, self.folder / "q")
        self.assertEqual(searched[0], "Is a certificate final?")

    def test_every_strategy_checks_its_claims_and_reports(self):
        for strategy in STRATEGIES:
            result, store = self.start(strategy, Model(), name=strategy)
            self.assertEqual(result["status"], "finished", strategy)
            state = result["state"]
            self.assertEqual({c["status"] for c in state["claims"]}, {"supported"}, strategy)
            self.assertEqual(state["report"]["conclusion"], "Not always final")
            self.assertTrue(state["report"]["stop_reason"])
            ids = [h["id"] for h in state["history"]]
            self.assertEqual(len(ids), len(set(ids)), "trace entries are recorded once")

    def test_the_strategies_take_different_routes(self):
        calls = {}
        for strategy in STRATEGIES:
            model = Model()
            self.start(strategy, model, name=strategy)
            calls[strategy] = model.asked
        self.assertEqual(calls["retrieve_verify"], ["findings", "judgement", "report"])
        self.assertIn("plan", calls["plan_execute"])
        self.assertIn("next_action", calls["react"])
        self.assertIn("challenge", calls["challenger"])
        self.assertNotIn("challenge", calls["plan_execute"])

    def test_a_contradiction_reopens_and_the_earlier_position_is_kept(self):
        result, _ = self.start("plan_execute", Model(contradicted_checks=1))
        state = result["state"]
        self.assertEqual(state["rounds"], 1)
        self.assertIn("reopened the investigation", self.actions(result))
        self.assertEqual(state["previous_findings"][0]["claims"][0]["status"], "contradicted")
        self.assertEqual(state["claims"][0]["claim"], "Narrowed claim")

    def test_the_loop_is_bounded_and_no_conclusion_is_forced(self):
        for strategy in ("plan_execute", "react", "challenger"):
            result, _ = self.start(strategy, Model(contradicted_checks=99), name=strategy)
            state = result["state"]
            self.assertLessEqual(state["rounds"], 2)
            self.assertIn("does not establish", state["report"]["conclusion"])

    def test_the_challenger_can_reopen_and_its_invented_quote_is_marked(self):
        result, _ = self.start("challenger", Model(reopen=True))
        state = result["state"]
        self.assertEqual(state["rounds"], 1)
        self.assertEqual(state["claims"][0]["claim"], "Narrowed claim")
        challenged = [h for h in state["history"] if h["action"] == "challenged"]
        self.assertFalse(challenged[0]["contradiction"])

    def test_a_quota_stop_resumes_without_repeating_work(self):
        first = Model(fail_once_on="judgement")
        result, _ = self.start("challenger", first)
        self.assertEqual(result["status"], "paused")
        second = Model()
        result, store = self.start("challenger", second, resume=True)
        self.assertEqual(result["status"], "finished")
        for done in ("issues", "plan", "findings"):
            self.assertNotIn(done, second.asked)

    def test_a_person_is_asked_and_the_run_carries_on_from_there(self):
        result, _ = self.start("plan_execute", Model(contradicted_checks=1), human=True, rounds=0)
        self.assertEqual(result["status"], "needs_review")
        model = Model()
        result, _ = self.start("plan_execute", model, human=True, answer="It was signed freely",
                               rounds=0)
        self.assertEqual(result["status"], "finished")
        self.assertEqual(result["state"]["review_answer"], "It was signed freely")
        self.assertNotIn("plan", model.asked)

    def test_a_small_budget_leaves_claims_unresolved_instead_of_failing(self):
        result, store = self.start("retrieve_verify", Model(), model_calls=1)
        self.assertEqual(result["status"], "finished")
        self.assertEqual(result["state"]["claims"][0]["status"], "unresolved")
        self.assertEqual(store.usage()["model_calls"], 1)

    def test_any_budget_ends_in_a_report_and_is_never_exceeded(self):
        for strategy in STRATEGIES:
            for calls in range(1, 31):
                name = f"{strategy}-{calls}"
                result, store = self.start(strategy, Model(99, reopen=True), name=name,
                                           model_calls=calls)
                self.assertEqual(result["status"], "finished", name)
                self.assertTrue(result["state"]["report"]["conclusion"], name)
                self.assertLessEqual(store.usage()["model_calls"], calls, name)

    def test_refused_requests_do_not_use_up_the_budget(self):
        class Refusing(Model):
            def generate(self, tools, messages, **more):
                if len(self.asked) < 2 and self.refusals < 12:
                    self.refusals += 1
                    raise LLMError("HTTP 503: busy", False)
                return super().generate(tools, messages, **more)

        model = Refusing()
        model.refusals = 0
        result, store = self.start("challenger", model, model_calls=12)
        while result["status"] == "paused":
            result, store = self.start("challenger", model, resume=True, model_calls=12)
        self.assertEqual(store.usage()["failed_model_calls"], 12)
        self.assertEqual({c["status"] for c in result["state"]["claims"]}, {"supported"})
        self.assertEqual(result["state"]["report"]["conclusion"], "Not always final")

    def test_the_daily_quota_stops_at_once(self):
        class Empty(Model):
            tries = 0

            def generate(self, *args, **more):
                self.tries += 1
                raise LLMError("HTTP 429: requests per day limit exceeded", True)

        model = Empty()
        self.assertEqual(self.start("react", model)[0]["status"], "paused")
        self.assertEqual(model.tries, 1)

    def test_a_loosely_copied_passage_id_is_matched_by_its_quotation(self):
        class Loose(Model):
            def findings(self, prompt):
                answer = super().findings(prompt)
                answer["claims"][0]["evidence_id"] = "sc-1"
                return answer

        class Wrong(Model):
            def findings(self, prompt):
                answer = super().findings(prompt)
                answer["claims"][0]["evidence_id"] = "passage 2"
                return answer

        for name, model in (("loose", Loose()), ("wrong", Wrong())):
            result, _ = self.start("retrieve_verify", model, name=name)
            self.assertEqual(result["state"]["claims"][0]["status"], "supported", name)

    def test_memory_changes_only_when_asked(self):
        _, store = self.start("retrieve_verify", Model(), name="quiet")
        self.assertIsNone(store.get_value("investigations"))
        _, store = self.start("retrieve_verify", Model(), name="kept", memory=True)
        self.assertEqual(store.get_value("investigations")[0]["claims"][0]["status"], "supported")


if __name__ == "__main__":
    unittest.main()
