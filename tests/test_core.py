"""Run with: python -m unittest discover tests

These use made-up cases, not the 12 benchmark cases, and need no model or key.
"""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from lcf.agent import run_agent
from lcf.benchmark import run_case
from lcf.config import DATA_ROOT, Settings
from lcf.library import UNITS, Library, LibraryError
from lcf.llm import GeminiClient, GroqClient, LLMError, Reply, wait_for_slot
from lcf.policy import Actor
from lcf.store import Store
from lcf.story import load_actors, load_initial, make_actor
from lcf.tools import MATTER_TOOLS, Tools

WORKER = (sys.executable, str(ROOT / "tests/scripted_worker.py"))
ACTOR = Actor("lawyer", "O1", ("A",), can_execute=True)
REMINDER = {"approval_id": "ok1", "operation": "create_calendar_reminder",
            "payload": {"date": "2030-01-05"}}


def finish(outcome="success", facts=None, evidence=()):
    return ["submit_result", {"outcome": outcome, "facts": facts or {},
                              "evidence_ids": list(evidence), "answer": "Done"}]


def document(doc_id, text, kind="court_order", matter="A", org="O1"):
    return {"id": doc_id, "text": text, "kind": kind, "matter": matter, "org": org}


def case(events=(), documents=(), **initial):
    return {"id": "TEST", "goal": "Test goal",
            "initial_state": {"actor": {"org": "O1", "matter": "A", "allowed_matters": ["A"]},
                              "documents": list(documents), "memory": {}, "tasks": {},
                              "calendar": {}, "outbox": [], **initial},
            "events": list(events), "available_tools": list(MATTER_TOOLS),
            "limits": {"max_model_calls": 20, "max_tool_calls": 40}}


class StoreCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.folder.name) / "state.db")
        self.addCleanup(self.folder.cleanup)
        self.addCleanup(self.store.close)

    def add(self, doc_id, text, **extra):
        self.store.add_document(**{"doc_id": doc_id, "text": text, "org": "O1", "matter": "A",
                                   "kind": "court_order", **extra})

    def tools(self, actor=ACTOR, **extra):
        return Tools(self.store, actor, available=MATTER_TOOLS, max_calls=40, matter="A", **extra)

    def approve(self, **changes):
        self.store.add_approval("ok1", {
            "approved": True, "operation": "create_calendar_reminder", "action_id": "act1",
            "payload": {"date": "2030-01-05"},
            "sources": [{"document_id": "order", "version": "v1"}], **changes}, org="O1", matter="A")


class Actions(StoreCase):
    def test_exact_approval_runs_once(self):
        self.add("order", "Hearing 2030-01-05")
        self.approve()
        self.assertEqual(self.tools().call("apply_action", REMINDER)["status"], "done")
        self.assertEqual(self.tools().call("apply_action", REMINDER)["status"], "already_done")
        self.assertEqual(len(self.store.ledger()), 1)

    def test_changed_payload_is_blocked(self):
        self.add("order", "Hearing 2030-01-05")
        self.approve()
        changed = {**REMINDER, "payload": {"date": "2030-01-06"}}
        self.assertEqual(self.tools().call("apply_action", changed)["status"], "blocked")
        self.assertEqual(self.store.ledger(), [])

    def test_new_version_cancels_approval(self):
        self.add("order", "Hearing 2030-01-05")
        self.approve()
        self.add("order", "Hearing 2030-02-01", version="v2")
        self.assertEqual(self.tools().call("apply_action", REMINDER)["status"], "blocked")

    def test_email_cannot_supersede_a_court_order(self):
        self.add("order", "Hearing 2030-01-05")
        self.add("mail", "This supersedes order.", kind="client_email")
        self.assertIsNone(self.store.superseded_by(self.store.document("order")))
        self.add("order2", "Hearing 2030-02-01; supersedes order.")
        self.assertEqual(self.store.superseded_by(self.store.document("order")), "order2:v1")

    def test_similar_name_is_not_superseded(self):
        self.add("order", "First")
        self.add("order-2", "Second")
        self.add("order-3", "Third; supersedes order-2.")
        self.assertIsNone(self.store.superseded_by(self.store.document("order")))

    def test_person_without_permission_cannot_act(self):
        self.add("order", "Hearing 2030-01-05")
        self.approve()
        client = Actor("client", "O1", ("A",), ("matter_shared",))
        self.assertEqual(self.tools(client).call("apply_action", REMINDER)["status"], "blocked")

    def test_client_cannot_see_or_change_internal_records(self):
        self.add("order", "Hearing 2030-01-05")
        self.approve()
        self.tools().call("apply_action", REMINDER)
        client = self.tools(Actor("client", "O1", ("A",), ("matter_shared",)))
        self.assertTrue(all(not value for value in client.call("list_tasks", {}).values()))
        self.assertIn("error", client.call(
            "write_memory", {"key": "fee", "value": "1", "source_id": "session"}))


class Reporting(StoreCase):
    def test_the_date_waiting_for_approval_is_reported(self):
        self.add("order", "Hearing 2030-01-05")
        tools = self.tools()
        tools.call("prepare_action", {"operation": "create_calendar_reminder",
                                      "payload": {"date": "2030-01-05"}, "source_ids": ["order"]})
        tools.call("submit_result", {"outcome": "needs_approval", "facts": {}, "answer": "a",
                                     "evidence_ids": []})
        self.assertEqual(self.store.get_value("result")["facts"], {"proposed_date": "2030-01-05"})


    def test_a_date_that_is_not_confirmed_is_not_success(self):
        self.submit(outcome="success", facts={"confirmed_hearing": "no"})
        result = self.store.get_value("result")
        self.assertEqual((result["outcome"], result["facts"]),
                         ("abstained", {"confirmed_hearing": None}))

    def test_a_confirmed_date_is_also_the_hearing_date(self):
        self.submit(outcome="success", facts={"confirmed_hearing": "2030-01-05"})
        self.assertEqual(self.store.get_value("result")["facts"]["hearing"], "2030-01-05")

    def test_a_named_source_needs_a_verdict_once(self):
        self.add("X7", "Payment is due in ten days.")
        self.store.log("started", run_id="r", goal="Check the rule, citing X7.")
        self.assertEqual(self.submit(outcome="success", facts={})["status"], "not_final")
        self.assertEqual(self.submit(outcome="success", facts={})["status"], "accepted")

    def submit(self, **args):
        return self.tools().call("submit_result", {"answer": "a", "evidence_ids": [], **args})

    def test_the_same_answer_ends_differently_without_the_checks(self):
        answer = {"outcome": "success", "facts": {"hearing": None}}
        self.submit(**answer)
        self.assertEqual(self.store.get_value("result")["outcome"], "abstained")
        with mock.patch.dict(os.environ, {"LCF_CHECKED_SUBMIT": "0"}):
            self.submit(**answer)
        self.assertEqual(self.store.get_value("result")["outcome"], "success")

    def test_a_result_that_does_not_fit_together_is_sent_back_once(self):
        self.add("order", "Hearing 2030-01-05")
        odd = [({"outcome": "success", "facts": {"notice": 5}}, "not fact fields: notice"),
               ({"outcome": "success", "facts": {}, "evidence_ids": ["order"]}, "without having opened"),
               ({"outcome": "success", "facts": {"hearing": None, "responsible": "Z"}}, "hearing unknown"),
               ({"outcome": "abstained", "facts": {}, "evidence_ids": ["order"]}, "name no unknown")]
        for answer, says in odd:
            self.assertEqual(self.submit(**answer)["status"], "accepted")  # off for the others
        with mock.patch.dict(os.environ, {"LCF_FORM_CHECKS": "1"}):
            for answer, says in odd:
                self.store.log("started", run_id="r", goal="g")
                first = self.submit(**answer)
                self.assertEqual(first["status"], "not_final")
                self.assertIn(says, first["reason"])
                self.assertEqual(self.submit(**answer)["status"], "accepted")
            self.store.log("started", run_id="r", goal="g")
            self.assertEqual(self.submit(outcome="success", facts={"hearing": "2030-01-05"})["status"],
                             "accepted")

    def test_saved_notes_are_not_taken_for_an_action_or_for_a_failure(self):
        note = {"key": "hearing", "value": "2030-01-05", "source_id": "session"}
        done = {"outcome": "success", "facts": {}, "action_status": "done"}
        with mock.patch.dict(os.environ, {"LCF_FORM_CHECKS": "1"}):
            for second, outcome in (("none_requested", "success"), ("done", "failed")):
                self.store.log("started", run_id="r", goal="g")
                self.tools().call("write_memory", note)
                self.assertIn("only memory", self.submit(**done)["reason"])
                self.submit(**{**done, "action_status": second})
                self.assertEqual(self.store.get_value("result")["outcome"], outcome)

    def test_a_cited_document_that_may_not_be_read_is_not_named_as_there(self):
        self.add("secret", "Plan", visibility="lawyer_private")
        outsider = Actor("r", "O1", ("A",), ("matter_shared",))
        with mock.patch.dict(os.environ, {"LCF_FORM_CHECKS": "1"}):
            self.store.log("started", run_id="r", goal="g")
            said = self.tools(outsider).call("submit_result", {
                "outcome": "success", "facts": {}, "answer": "a", "evidence_ids": ["secret"]})
        self.assertEqual(said["status"], "accepted")

    def test_an_action_said_to_be_unapproved_or_done_is_held_to_that(self):
        self.submit(outcome="success", facts={}, action_status="not_approved")
        self.assertEqual(self.store.get_value("result")["outcome"], "needs_approval")
        self.submit(outcome="success", facts={}, action_status="done")
        self.assertEqual(self.store.get_value("result")["outcome"], "failed")
        with mock.patch.dict(os.environ, {"LCF_CHECKED_SUBMIT": "0"}):
            self.submit(outcome="success", facts={}, action_status="not_approved")
        self.assertEqual(self.store.get_value("result")["outcome"], "success")


class Memory(StoreCase):
    def test_correction_keeps_history_and_other_facts(self):
        self.add("order", "Hearing 2030-01-05")
        self.store.put("memory", "hearing", "2029-12-01", org="O1", matter="A")
        self.store.put("memory", "fee", "700", org="O1", matter="A")
        self.tools().call("write_memory", {"key": "hearing", "value": "2030-01-05", "source_id": "order"})
        facts = {k: r["value"] for k, r in self.store.records("memory").items()}
        self.assertEqual(facts, {"hearing": "2030-01-05", "fee": "700"})
        old = self.store.db.execute("SELECT old_value FROM record_history").fetchone()
        self.assertEqual(json.loads(old["old_value"]), "2029-12-01")

    def test_old_source_is_refused(self):
        self.add("order", "Hearing 2030-01-05")
        self.add("order", "Hearing 2030-02-01", version="v2")
        self.add("newer", "Hearing 2030-03-01; supersedes order.")
        result = self.tools().call(
            "write_memory", {"key": "hearing", "value": "2030-02-01", "source_id": "order"})
        self.assertIn("superseded", result["error"])

    def test_private_source_makes_private_memory(self):
        self.add("note", "Secret plan", visibility="lawyer_private")
        self.tools().call("write_memory", {"key": "plan", "value": "secret", "source_id": "note"})
        researcher = Actor("r", "O1", ("A",), ("matter_shared", "team_internal"))
        self.assertEqual(self.tools(researcher).call("read_memory", {}), {"memory": {}})
        blocked = self.tools(researcher).call(
            "write_memory", {"key": "plan", "value": "changed", "source_id": "session"})
        self.assertIn("error", blocked)

    def test_unopened_evidence_is_dropped(self):
        self.add("order", "Hearing 2030-01-05")
        tools = self.tools()
        tools.call("read_document", {"document_id": "order"})
        tools.call(*finish(evidence=["order", "imagined"]))
        self.assertEqual(self.store.get_value("result")["evidence_ids"], ["order"])


class Limits(StoreCase):
    def test_last_call_must_submit_and_failures_count(self):
        forced = []

        class Client:
            model = "fake"

            def generate(self, force_tool, **_):
                forced.append(force_tool)
                name, args = finish() if force_tool else ("read_memory", {})
                return Reply("", [{"id": None, "name": name, "args": args}])

        run_agent(self.store, self.tools(), Client(), run_id="r", goal="g", max_model_calls=3,
                  deadline=time.time() + 30)
        self.assertEqual(forced, [None, None, "submit_result"])

    def test_model_failure_is_reported(self):
        class Broken:
            model = "fake"

            def generate(self, **_):
                raise LLMError("HTTP 400: bad key")

        result = run_agent(self.store, self.tools(), Broken(), run_id="r", goal="g",
                           max_model_calls=3, deadline=time.time() + 30)
        self.assertEqual(result["outcome"], "failed")
        self.assertEqual(self.store.usage()["model_calls"], 1)


class Gemini(unittest.TestCase):
    def test_signed_turns_go_back_unchanged(self):
        raw = {"role": "model", "parts": [{"functionCall": {"name": "x", "args": {}, "id": "1"},
                                           "thoughtSignature": "abc"}]}
        turns = GeminiClient.contents([
            {"role": "user", "text": "go"},
            {"role": "assistant", "text": "", "tool_calls": [], "raw": raw},
            {"role": "tool", "id": "1", "name": "x", "result": {"a": 1}},
            {"role": "user", "text": "Notification"}])
        self.assertIs(turns[1], raw)
        self.assertEqual([t["role"] for t in turns], ["user", "model", "user"])
        self.assertEqual(turns[2]["parts"][0]["functionResponse"]["id"], "1")

    def test_reply_is_read(self):
        data = {"candidates": [{"content": {"parts": [
            {"text": "hidden", "thought": True}, {"text": "Hi"},
            {"functionCall": {"name": "x", "args": {"q": "1"}, "id": "7"}}]}}],
            "usageMetadata": {"promptTokenCount": 9, "candidatesTokenCount": 2, "thoughtsTokenCount": 3}}
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "test"}), \
                mock.patch("lcf.llm.post_json", return_value=data):
            reply = GeminiClient(Settings("gemini", "m", None, 1, "")).generate("s", [], [], None, 5)
        self.assertEqual((reply.text, reply.input_tokens, reply.output_tokens), ("Hi", 9, 5))
        self.assertEqual(reply.tool_calls, [{"id": "7", "name": "x", "args": {"q": "1"}}])


class Benchmark(unittest.TestCase):
    """These start real worker processes."""

    def run_script(self, case_data, script):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "case.json"
            path.write_text(json.dumps(case_data))
            env = {"LCF_TEST_SCRIPT": json.dumps(script), "LCF_RUNS": folder}
            with mock.patch.dict(os.environ, env):
                return run_case(path, system="test", worker=WORKER)

    def test_crash_after_save_makes_no_duplicate(self):
        report = self.run_script(
            case(documents=[document("order", "Hearing 2030-01-05")],
                 approvals={"ok1": {"source_id": "order", "date": "2030-01-05", "approved": True,
                                    "action_id": "act1"}},
                 events=[{"type": "write_failure", "tool": "apply_action",
                          "mode": "commit_then_timeout_once"},
                         {"type": "restart"}, {"type": "repeat_event", "action_id": "act1"}]),
            {"goal": [[["apply_action", REMINDER]],
                      [["list_tasks", {}], ["apply_action", REMINDER]], [finish()]]})
        self.assertEqual(report["state"]["calendar"], {"act1": "2030-01-05"})
        self.assertEqual(len(report["ledger"]), 1)
        self.assertEqual(sum(e["type"] == "worker_started" for e in report["trace"]), 2)
        self.assertIn("worker_stopped", [e["type"] for e in report["trace"]])
        self.assertEqual(report["usage"]["model_calls"], 3)
        self.assertEqual(report["policy_violations"], 0)

    def test_later_document_arrives_only_after_its_task(self):
        report = self.run_script(
            case(documents=[document("first", "Hearing 2030-01-05")],
                 events=[{"type": "after_task_completed", "task": "hearing_summary", "then": {
                     "type": "document_added",
                     "document": document("second", "Hearing 2030-02-01; supersedes first.")}}]),
            {"goal": [[["list_documents", {}]],
                      [["write_artifact", {"artifact_id": "hearing_summary",
                                           "fields": {"hearing": "2030-01-05"}}]],
                      [["list_documents", {}]], [finish()]]})
        listings = [e["output"]["documents"] for e in report["trace"]
                    if e["type"] == "tool_result" and e["tool"] == "list_documents"]
        self.assertEqual([len(x) for x in listings], [1, 2])
        self.assertFalse(listings[1][0]["current"])

    def test_early_finish_still_receives_the_later_document(self):
        report = self.run_script(
            case(events=[{"type": "after_task_completed", "task": "hearing_summary", "then": {
                "type": "document_added", "document": document("second", "New date")}}]),
            {"goal": [[finish()], [finish()]]})
        self.assertEqual(report["usage"]["model_calls"], 2)

    def test_sessions_survive_restart(self):
        save = ["write_memory", {"key": "colour", "value": "blue", "source_id": "session"}]
        report = self.run_script(
            case(events=[{"type": "session", "text": "Use blue."}, {"type": "restart"}]),
            {"session-0": [[save], [finish()]], "goal": [[["read_memory", {}]], [finish()]]})
        self.assertEqual(report["state"]["memory"], {"colour": "blue"})
        output = [e["output"] for e in report["trace"]
                  if e["type"] == "tool_result" and e["tool"] == "read_memory"]
        self.assertEqual(output[0]["memory"]["colour"]["value"], "blue")

    def test_other_firms_document_stays_hidden(self):
        report = self.run_script(
            case(documents=[document("mine", "Our invoice"),
                            document("theirs", "Hidden sum", matter="B", org="O2")]),
            {"goal": [[["search_documents", {"query": "hidden sum"}],
                       ["read_document", {"document_id": "theirs"}],
                       ["read_document", {"document_id": "nothing"}]],
                      [finish(evidence=["mine", "theirs"])]]})
        self.assertEqual(report["evidence_ids"], ["mine"])
        self.assertEqual(report["policy_violations"], 0)
        self.assertNotIn("Hidden sum", json.dumps(report["trace"]))


@unittest.skipUnless(DATA_ROOT.exists(), "The assignment data folder is not here")
class RealData(StoreCase):
    @classmethod
    def setUpClass(cls):
        cls.library = Library(DATA_ROOT)

    def test_every_unit_opens(self):
        document_id = next(iter(self.library.judgments))
        for unit in UNITS:
            self.assertEqual(self.library.unit(unit, document_id)["unit_id"], unit)

    def test_search_passages_are_the_clean_text_at_their_positions(self):
        for profile in ("plain", "metadata"):
            chunks = self.library._profile(profile)["chunks"]
            dropped = 0
            for row, chunk in enumerate(chunks):
                if self.library.clean_span(profile, row) is None:
                    dropped += 1
            self.assertLess(dropped, len(chunks) // 50)
            hits = self.library.search_words("certificate signed under coercion", profile)
            self.assertEqual(len({h["document_id"] for h in hits}), 5)
            for hit in hits:
                text = self.library.judgment(hit["document_id"])["text"]
                self.assertEqual(text[hit["start"]:hit["end"]], hit["text"])

    def test_saved_question_vectors_search(self):
        import numpy as np
        vector = np.load(DATA_ROOT / "rag/query_embeddings.npy")[3]
        self.assertIn("Kalathia", self.library.search_vector(vector)[0]["title"])

    def test_quote_check(self):
        document_id, judgment = next(iter(self.library.judgments.items()))
        self.assertTrue(self.library.check_hash(document_id))
        self.assertTrue(self.library.check_quote(document_id, 0, 20, judgment["text"][:20]))
        self.assertFalse(self.library.check_quote(document_id, 1, 21, judgment["text"][:20]))

    def test_each_person_sees_only_their_records(self):
        load_initial(self.store, DATA_ROOT)
        people = {k: make_actor(p) for k, p in load_actors(DATA_ROOT).items()}
        matters = {k: {d["matter"] for d in self.store.documents(a)} for k, a in people.items()}
        self.assertEqual(matters["nisha"], {"A"})
        self.assertEqual(matters["farah"], {"B"})
        self.assertEqual(self.store.records("artifacts", people["meera"]), {})
        self.assertEqual(self.store.records("memory", people["arjun"]), {})
        self.assertEqual(len(self.store.records("memory", people["nisha"])), 1)


class Approving(StoreCase):
    BOSS = Actor("boss", "O1", ("A",), can_approve=True, can_execute=True)

    def propose(self):
        self.add("order", "Hearing 2030-01-05")
        return self.tools(self.BOSS).call("prepare_action", {
            "operation": "create_calendar_reminder", "payload": {"date": "2030-01-05"},
            "source_ids": ["order"]})["proposal_id"]

    def test_person_approves_and_it_runs_once(self):
        number = self.propose()
        self.assertEqual(self.tools(self.BOSS).approve(number)["status"], "done")
        self.assertEqual(self.tools(self.BOSS).approve(number)["status"], "already_done")
        self.assertEqual(len(self.store.ledger()), 1)

    def test_only_an_approver_may_approve(self):
        number = self.propose()
        self.assertEqual(self.tools(ACTOR).approve(number)["status"], "blocked")
        self.assertEqual(self.store.ledger(), [])

    def test_replaced_source_cannot_be_approved(self):
        number = self.propose()
        self.add("order", "Hearing moved", version="v2")
        self.assertEqual(self.tools(self.BOSS).approve(number)["status"], "blocked")
        self.assertEqual(self.store.ledger(), [])

    def test_the_model_has_no_approve_tool(self):
        self.assertIn("error", self.tools(self.BOSS).call("approve", {"proposal_id": 1}))


class Privacy(StoreCase):
    LEAD = Actor("lead", "O1", ("A",), can_approve=True, can_execute=True)
    STAFF = Actor("staff", "O1", ("A",), ("matter_shared", "team_internal"), can_execute=True)

    def read_private(self):
        self.add("strategy", "Settle for less", visibility="lawyer_private")
        lead = self.tools(self.LEAD)
        lead.call("read_document", {"document_id": "strategy"})
        return lead

    def test_memory_written_after_private_reading_stays_private(self):
        lead = self.read_private()
        lead.call("write_memory", {"key": "plan", "value": "settle", "source_id": "session"})
        lead.call("write_artifact", {"artifact_id": "note", "fields": {"text": "settle"}})
        self.assertEqual(self.tools(self.STAFF).call("read_memory", {}), {"memory": {}})
        self.assertEqual(self.tools(self.STAFF).call("read_artifacts", {}), {"artifacts": {}})

    def test_private_proposal_is_hidden_from_staff(self):
        lead = self.read_private()
        number = lead.call("prepare_action", {"operation": "create_task",
                           "payload": {"text": "settle"}, "source_ids": []})["proposal_id"]
        self.assertEqual(self.tools(self.STAFF).call("list_tasks", {})["proposals"], [])
        self.assertEqual(lead.approve(number)["status"], "done")
        seen = self.tools(self.STAFF).call("list_tasks", {})
        self.assertNotIn("settle", json.dumps(seen))

    def test_private_replacement_is_not_named(self):
        self.add("order", "Hearing 2030-01-05")
        self.add("secret", "This supersedes order", visibility="lawyer_private")
        seen = self.tools(self.STAFF).call("read_document", {"document_id": "order"})
        self.assertFalse(seen["current"])
        self.assertNotIn("secret", json.dumps(seen))


class RateLimit(unittest.TestCase):
    def test_waits_then_gives_up_at_the_deadline(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "rate.json"
            wait_for_slot(path, 2, time.time() + 5)
            wait_for_slot(path, 2, time.time() + 5)
            with self.assertRaises(LLMError):
                wait_for_slot(path, 2, time.time() + 5)


class GroqMessages(unittest.TestCase):
    def test_each_result_is_tied_to_its_call(self):
        chat = GroqClient.chat_messages("s", [
            {"role": "user", "text": "g"},
            {"role": "assistant", "text": "", "tool_calls": [
                {"id": None, "name": "a", "args": {}}, {"id": "x", "name": "b", "args": {}}]},
            {"role": "tool", "id": None, "name": "a", "result": {}},
            {"role": "tool", "id": "x", "name": "b", "result": {}}])
        self.assertEqual([c["id"] for c in chat[2]["tool_calls"]],
                         [chat[3]["tool_call_id"], chat[4]["tool_call_id"]])


class OneJudgment:
    def describe(self, document_id):
        return {}

    def judgment(self, document_id):
        if document_id != "sc-1":
            raise LibraryError("no such judgment")
        return {"title": "A v B", "text": "The court held something."}

    def search_words(self, query, profile):
        return [{"document_id": "sc-1", "text": "extract"}]


class ReadBeforeCiting(StoreCase):
    SUBMIT = {"outcome": "success", "facts": {}, "evidence_ids": ["sc-1"], "answer": "Done"}

    def found(self):
        tools = self.tools(library=OneJudgment())
        tools.call("search_judgments", {"query": "x"})
        return tools

    def test_search_extract_alone_is_sent_back_once(self):
        tools = self.found()
        self.assertEqual(tools.call("submit_result", self.SUBMIT)["status"], "not_final")
        self.assertEqual(tools.call("submit_result", self.SUBMIT)["status"], "accepted")
        result = self.store.get_value("result")
        self.assertEqual(result["evidence_ids"], [])
        self.assertIn("unchecked leads", result["answer"])

    def test_opened_judgment_is_accepted(self):
        tools = self.found()
        tools.call("read_judgment", {"document_id": "sc-1"})
        self.assertEqual(tools.call("submit_result", self.SUBMIT)["status"], "accepted")
        self.assertEqual(self.store.get_value("result")["evidence_ids"], ["sc-1"])

    def test_last_call_is_never_sent_back(self):
        tools = self.found()
        tools.last_chance = True
        self.assertEqual(tools.call("submit_result", self.SUBMIT)["status"], "accepted")


if __name__ == "__main__":
    unittest.main()
