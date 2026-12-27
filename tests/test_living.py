"""New evidence: intake, affected findings, history, and human review, with a scripted model."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from lcf.config import DATA_ROOT
from lcf.llm import LLMError, Reply
from test_investigation import Shelf
from test_api import TOKEN, Model, TestClient, create_app

if TestClient:
    from lcf.investigation import living
    from lcf.investigation.checkpoints import saved_state
    from lcf.investigation.runner import run_one
    from lcf.story import load_actors, make_actor

NOTICE = "The supplier now says the certificate was signed freely after payment in full."


class Script(Model):
    """Adds the answers the challenger and the matter file need."""
    supports, outcome, stop_at = "yes", "revised", None

    def generate(self, tools, messages, **kwargs):
        name, prompt = tools[0]["name"], messages[0]["text"]
        if name == self.stop_at:
            type(self).stop_at = None
            raise LLMError("HTTP 429: per day", False)
        if name == "affected":
            saved = prompt.split("Saved findings:\n")[1].split("\n\nNew documents")[0].split("\n")
            args = {"findings": [
                {"finding_id": saved[0].split(":")[0], "why": "it changes the account",
                 "quote": "the certificate was signed freely after payment"},
                {"finding_id": saved[0].split(":")[0], "why": "x", "quote": "words not there"},
                {"finding_id": "invented", "why": "x", "quote": NOTICE}]}
        elif name == "changes":
            found = prompt.split("Earlier findings:\n")[1].split(":")[0]
            args = {"findings": [{"finding_id": found, "outcome": self.outcome,
                                  "claim_number": 1, "what_changed": "now narrower"}]}
        elif name == "judgement":
            args = {"supports": self.supports, "context_changes_it": False,
                    "goes_too_far": False, "reason": "r", "contrary_passage": 0}
        elif name == "plan":
            args = {"enquiries": [{"issue": "i", "query": "certificate claim",
                                   "resource": "judgments", "why": "w"}]}
        elif name == "enquiries":
            args = {"queries": ["certificate"]}
        elif name == "challenge":
            args = {"objections": [], "search_again": [], "reopen": False}
        else:
            return super().generate(tools, messages, **kwargs)
        return Reply("", [{"id": name, "name": name, "args": args}], None, 1, 1)


@unittest.skipUnless(TestClient and (DATA_ROOT / "research/questions.jsonl").exists(),
                     "needs fastapi and the assignment data")
class Living(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.folder, self.events = Path(folder.name), []
        Script.supports, Script.outcome, Script.stop_at = "yes", "revised", None
        env = mock.patch.dict(os.environ, {"LCF_API_TOKEN": TOKEN})
        env.start()
        self.addCleanup(env.stop)
        from_file = mock.patch("lcf.config._from_file", set())  # .env must not replace the test's token
        from_file.start()
        self.addCleanup(from_file.stop)
        app = create_app(self.folder, Script, lambda e: self.events.append(e) or True)
        self.client = TestClient(app, headers={"X-API-Token": TOKEN})
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def wait(self, investigation_id):
        for _ in range(400):
            job = self.client.get(f"/investigations/{investigation_id}",
                                  params={"actor_id": "arjun"}).json()
            if job["status"] not in ("queued", "running"):
                return job
            time.sleep(0.05)
        self.fail("the run did not end")

    def first_run(self):
        started = self.client.post("/investigations", json={
            "actor_id": "arjun", "question_id": "R01", "strategy": "retrieve_verify",
            "remember": True}).json()
        self.assertEqual(self.wait(started["investigation_id"])["status"], "finished")

    def send(self, actor="arjun", matter="A", **body):
        return self.client.post(f"/matters/{matter}/evidence", json={"actor_id": actor, **body})

    def findings(self, actor="arjun"):
        return self.client.get("/matters/A/findings", params={"actor_id": actor}).json()["findings"]

    def recheck(self, sent):
        job = self.client.post(f"/evidence/{sent['intake_id']}/review").json()
        return job["investigation_id"], self.wait(job["investigation_id"])

    def document(self, text=NOTICE, **more):
        return {"documents": [{"document_id": "matter-a-letter", "text": text, **more}]}

    def test_new_evidence_revises_a_finding_and_keeps_the_old_one(self):
        self.first_run()
        before = self.findings()
        self.assertTrue(before)
        sent = self.send(**self.document()).json()
        self.assertEqual([e["type"] for e in self.events][-1], "evidence.stored")
        run, job = self.recheck(sent)
        self.assertEqual(job["status"], "finished", job)
        result = self.client.get(f"/investigations/{run}/result",
                                 params={"actor_id": "arjun"}).json()
        self.assertEqual([c["outcome"] for c in result["changes"]["findings"]], ["revised"])
        after = next(f for f in self.findings() if f["finding_id"] == before[0]["finding_id"])
        self.assertEqual(after["because_of"], "matter-a-letter:v1")
        self.assertEqual([e["claim"] for e in after["earlier"]], [before[0]["claim"]])
        self.assertNotIn("investigation.contradiction", [e["type"] for e in self.events])
        again = self.client.post(f"/evidence/{sent['intake_id']}/review").json()
        self.assertTrue(again["duplicate"])

    def test_a_finding_is_not_upheld_without_a_checked_claim(self):
        self.first_run()
        Script.supports, Script.outcome = "no", "upheld"
        sent = self.send(**self.document()).json()
        run, _ = self.recheck(sent)
        result = self.client.get(f"/investigations/{run}/result",
                                 params={"actor_id": "arjun"}).json()
        self.assertEqual([c["outcome"] for c in result["changes"]["findings"]], ["unresolved"])
        self.assertIn("unresolved", {f["status"] for f in self.findings()})

    def test_a_quota_stop_while_comparing_carries_on(self):
        self.first_run()
        for stop in ("affected", "changes"):
            Script.stop_at = stop
            sent = self.send(**self.document(text=f"{NOTICE} Letter about {stop}.")).json()
            run, job = self.recheck(sent)
            self.assertEqual(job["status"], "paused", stop)
            self.client.post(f"/investigations/{run}/resume", json={"actor_id": "arjun"})
            self.assertEqual(self.wait(run)["status"], "finished", stop)

    def test_duplicates_versions_and_limits_on_who_may_send_what(self):
        self.assertEqual(self.send(**self.document()).json()["results"][0]["result"], "stored")
        same = self.send(**self.document()).json()
        self.assertEqual((same["results"][0]["result"], same["intake_id"]), ("duplicate", None))
        newer = self.send(**self.document(text=NOTICE + " Corrected.")).json()["results"][0]
        self.assertEqual((newer["document"], newer["replaces"]), ("matter-a-letter:v2", "v1"))
        secret = self.document(text=NOTICE + " Private.", visibility="team_internal")
        self.assertEqual(self.send(**secret).status_code, 422)
        self.assertEqual(self.send("farah", **self.document()).status_code, 403)
        self.assertEqual(self.send(story_documents=["matter-b-response:v1"]).status_code, 422)
        order = {"documents": [{"document_id": "matter-a-order", "text": NOTICE,
                                "kind": "court_order"}]}
        self.assertEqual(self.send("meera", **order).status_code, 422)
        self.assertEqual(self.send("meera", **self.document(text=NOTICE + " No.")).status_code, 422)
        self.assertEqual(self.send(documents=[]).status_code, 422)

    def test_a_client_sees_none_of_the_firms_findings(self):
        self.first_run()
        self.assertEqual(self.findings("meera"), [])
        self.assertEqual(self.client.get("/matters/A/findings",
                                         params={"actor_id": "farah"}).status_code, 403)

    def test_nothing_saved_means_no_model_calls(self):
        sent = self.send(**self.document()).json()
        job = self.client.post(f"/evidence/{sent['intake_id']}/review").json()
        self.assertEqual(job["status"], "nothing_to_review")

    def test_a_contradiction_waits_for_a_lawyer_then_carries_on(self):
        Script.supports = "contradicts"
        run = self.client.post("/investigations", json={
            "actor_id": "arjun", "question_id": "R01", "strategy": "challenger",
            "human_review": True, "budget": {"rounds": 0}}).json()["investigation_id"]
        self.assertEqual(self.wait(run)["status"], "needs_review")
        for url, code in (("http://example.com/x", 422), ("http://127.0.0.1:5678/form/x", 200)):
            self.assertEqual(self.client.post(f"/investigations/{run}/review-link",
                                              json={"url": url}).status_code, code)
        waiting = self.client.get("/reviews", params={"actor_id": "nisha"}).json()["reviews"]
        self.assertEqual(waiting[0]["answer_here"], "http://127.0.0.1:5678/form/x")
        self.assertTrue(waiting[0]["claims"])
        self.assertEqual(self.client.get("/reviews", params={"actor_id": "meera"}).json(),
                         {"reviews": []})
        url = f"/investigations/{run}/resume"
        self.assertEqual(self.client.post(url, json={"actor_id": "meera", "answer": "x"})
                         .status_code, 404)
        self.client.post(url, json={"actor_id": "nisha", "answer": "Assume it was signed late"})
        self.assertEqual(self.wait(run)["status"], "finished")

    def test_the_supplied_r03_bundle_marks_the_replaced_response(self):
        store = living.open_matter(self.folder / "matter")
        self.addCleanup(store.close)
        arjun = make_actor(load_actors(DATA_ROOT)["arjun"])
        living._save(store, arjun, "A", "f1", {
            "claim": "Horizon gave a payment date", "document_id": "matter-a-response",
            "source_version": "v1", "quote": "q", "status": "supported", "state": "current"})
        sent = self.send(story_documents=["matter-a-response:v2", "matter-a-meeting:v2"],
                         question_id="R03").json()
        self.assertEqual(len(sent["stored"]), 2)
        calls = living.Store(self.folder / "calls.db")
        self.addCleanup(calls.close)

        class Quiet:
            model = "quiet"

            def generate(self, *a, **k):
                return Reply("", [{"id": "a", "name": "affected", "args": {"findings": []}}],
                             None, 1, 1)

        touched = living.find_affected(store, arjun, "A", sent["stored"], Quiet(), calls)
        self.assertEqual(touched["f1"]["by"], "code")

    # --- citations, upkeep and the lists the screens use ---------------------------
    def cite(self, actor="arjun", **changes):
        judgment = next(living.read_jsonl(DATA_ROOT / "documents/judgments.jsonl").__iter__())
        body = {"actor_id": actor, "document_id": judgment["document_id"],
                "claim": "The court decided this point", "quote":
                " ".join(judgment["text"].split()[40:60]), **changes}
        return self.client.post("/citations", json=body)

    def verdict(self, **changes):
        run = self.cite(**changes).json()["investigation_id"]
        self.assertEqual(self.wait(run)["status"], "finished")
        return self.client.get(f"/investigations/{run}/result",
                               params={"actor_id": changes.get("actor", "arjun")}).json()

    def test_a_citation_is_verified_rejected_or_left_unresolved(self):
        self.assertEqual(self.verdict()["report"]["citation"], "verified")
        invented = self.verdict(quote="words that no judge has ever written in this case")
        self.assertEqual(invented["report"]["citation"], "rejected")
        self.assertEqual(invented["usage"]["model_calls"], 0)
        self.assertEqual(self.verdict(document_id="sc-0000000000000000")["report"]["citation"],
                         "rejected")
        self.send(story_documents=["matter-a-response:v2"])
        old = self.verdict(document_id="matter-a-response", source_version="v1", kind="record_fact")
        self.assertEqual(old["report"]["citation"], "unresolved")

    def test_a_citation_check_stopped_by_quota_carries_on(self):
        Script.stop_at = "judgement"
        run = self.cite().json()["investigation_id"]
        self.assertEqual(self.wait(run)["status"], "paused")
        self.client.post(f"/investigations/{run}/resume", json={"actor_id": "arjun"})
        self.assertEqual(self.wait(run)["status"], "finished")

    def test_a_client_cannot_check_a_private_document(self):
        sent = self.send(**self.document(visibility="team_internal"))
        self.assertEqual(sent.status_code, 201, sent.text)
        answer = self.verdict(actor="meera", document_id="matter-a-letter", kind="record_fact",
                              quote=NOTICE)
        self.assertEqual(answer["claims"][0]["reason"], "No such source is available")

    def test_upkeep_finds_outdated_findings_once_and_missed_evidence(self):
        self.assertEqual(self.client.post("/upkeep").json(),
                         {"checked": 0, "outdated": [], "broken": [], "recheck": []})
        self.first_run()
        store = living.open_matter(self.folder / "matter")
        arjun = make_actor(load_actors(DATA_ROOT)["arjun"])
        first = store.document("matter-a-response", "v1")
        quote = " ".join(first["text"].split()[:10])
        for name, words in (("good", quote), ("bad", "a quotation that is not in there")):
            living._save(store, arjun, "A", name, {
                "claim": "Horizon gave a date", "document_id": "matter-a-response",
                "source_version": "v1", "quote": words, "status": "supported",
                "state": "current"})
        self.assertEqual(self.client.post("/upkeep").json()["outdated"], [])
        # A newer version is saved, but the event about it was never acted on.
        living.take_in(store, arjun, "A", [living.from_story("matter-a-response:v2")])
        store.close()
        report = self.client.post("/upkeep").json()
        self.assertEqual((sorted(report["outdated"]), report["broken"]), (["bad", "good"], ["bad"]))
        self.assertEqual(len(report["recheck"]), 1)
        self.assertEqual(self.events[-1]["type"], "evidence.stored")
        Script.outcome = "unresolved"
        run, job = self.recheck({"intake_id": report["recheck"][0]})
        self.assertEqual(job["status"], "finished")
        after = self.client.post("/upkeep").json()
        self.assertEqual((after["outdated"], after["recheck"]), ([], []))

    def test_the_screens_get_the_list_and_the_workings(self):
        self.first_run()
        listed = self.client.get("/investigations", params={"actor_id": "arjun"}).json()
        run = listed["investigations"][0]
        self.assertEqual((run["kind"], run["status"]), ("investigation", "finished"))
        for outsider in ("meera", "farah"):
            self.assertEqual(self.client.get("/investigations", params={"actor_id": outsider})
                             .json(), {"investigations": []})
            self.assertEqual(self.client.get(
                f"/investigations/{run['investigation_id']}/workings",
                params={"actor_id": outsider}).status_code, 404)
        shown = self.client.get(f"/investigations/{run['investigation_id']}/workings",
                                params={"actor_id": "arjun"}).json()
        self.assertTrue(shown["evidence"] and shown["history"] and shown["claims"])
        self.assertNotIn("question", shown)


@unittest.skipUnless(TestClient and (DATA_ROOT / "story/documents.jsonl").exists(),
                     "needs fastapi and the assignment data")
class OwnQuestions(unittest.TestCase):
    """A question about the matter itself is answered from the matter's own documents."""

    def test_every_strategy_can_cite_the_matter_file(self):
        class AboutTheMatter:
            model = "scripted-test"

            def generate(self, tools, messages, **_):
                name, prompt = tools[0]["name"], messages[0]["text"]
                self.prompts.append((name, prompt))
                answer = {
                    "findings": {"conclusion": "A payment dispute", "missing_facts": [], "claims": [{
                        "claim": "Aster says it is owed payment by Horizon",
                        "kind": "party_assertion", "evidence_id": "matter-a-petition",
                        "quote": "Aster Components claims payment from Horizon Assemblies"}]},
                    "judgement": {"supports": "yes", "context_changes_it": False, "reason": "r",
                                  "goes_too_far": False, "contrary_passage": 0},
                    "next_action": {"action": "finish"},
                    "issues": {"legal_issues": ["What is claimed?"], "factual_issues": []},
                    "report": {"conclusion": "A payment dispute"}}.get(name, {})
                return Reply("", [{"id": name, "name": name, "args": answer}], None, 1, 1)

        for strategy in ("retrieve_verify", "plan_execute", "react", "challenger"):
            model = AboutTheMatter()
            model.prompts = []
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
                result = run_one(strategy, {"question": "What is this case about?",
                                            "actor_id": "nisha", "matter_id": "A"},
                                 "plain", Shelf(), model, folder=Path(folder) / "r")
            claims = result["state"]["claims"]
            self.assertEqual([c["status"] for c in claims], ["supported"], strategy)
            self.assertEqual(claims[0]["document_id"], "matter-a-petition")
            asked = next(p for n, p in model.prompts if n == "findings")
            self.assertIn("Nisha: Lawyer leading matter A", asked)
            self.assertNotIn("Farah", asked)
            self.assertIn("the text is given with the question", asked)

    def auto(self, folder, replies, model=None, **extra):
        """Run "auto" with a model that gives these answers. Returns (result, tools it used)."""
        class Scripted:
            model = "scripted-test"
            used, broken = [], ""

            def generate(self, tools, messages, **_):
                name = tools[0]["name"]
                if name == self.broken:
                    raise LLMError("HTTP 429: per day", False)
                self.used.append(name)
                answer = replies.get(name, {})
                if isinstance(answer, list):
                    answer = answer.pop(0) if len(answer) > 1 else answer[0]
                return Reply("", [{"id": name, "name": name, "args": answer}], None, 1, 1)

        model = model or Scripted()
        result = run_one("auto", {"question": "Who is leading matter A?", "actor_id": "nisha",
                                  "matter_id": "A"}, "plain", Shelf(), model, folder=folder,
                         **extra)
        return result, model

    YES = {"supports": "yes", "context_changes_it": False, "reason": "r", "goes_too_far": False,
           "contrary_passage": 0}
    LEADER = {"route": "record", "why": "the team list says so", "answer": "Nisha leads matter A.",
              "document_id": "matter-a-team", "quote": "Nisha: Lawyer leading matter A"}
    CLAIM = {"conclusion": "c", "claims": [{
        "claim": "Aster claims payment", "kind": "party_assertion",
        "evidence_id": "matter-a-petition",
        "quote": "Aster Components claims payment from Horizon Assemblies"}]}

    def test_auto_answers_a_simple_question_from_the_record_in_two_requests(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            result, model = self.auto(Path(folder) / "r",
                                      {"triage": self.LEADER, "judgement": self.YES})
        self.assertEqual(result["state"]["report"]["conclusion"], "Nisha leads matter A.")
        self.assertEqual(model.used, ["triage", "judgement"])
        self.assertEqual(result["state"]["claims"][0]["document_id"], "matter-a-team")

    def test_auto_researches_when_its_own_answer_fails_the_check(self):
        for bad in ({"quote": "Farah: Lawyer leading matter A"}, {"document_id": "", "answer": ""}):
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
                result, model = self.auto(Path(folder) / "r", {
                    "triage": {**self.LEADER, **bad}, "judgement": self.YES,
                    "next_action": {"action": "finish"}, "findings": self.CLAIM,
                    "report": {"conclusion": "researched"}})
            self.assertEqual(result["state"]["report"]["conclusion"], "researched")
            self.assertEqual(result["state"]["route"], "research")
            self.assertIn("next_action", model.used)

    def test_auto_says_when_a_question_is_outside_and_challenges_a_disputed_one(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            result, model = self.auto(Path(folder) / "r", {"triage": {"route": "outside"}})
            self.assertIn("cannot be answered", result["state"]["report"]["conclusion"])
            self.assertEqual(model.used, ["triage"])
            result, model = self.auto(Path(folder) / "s", {
                "triage": {"route": "contested"}, "judgement": self.YES, "findings": self.CLAIM,
                "issues": {"legal_issues": ["x"], "factual_issues": []},
                "report": {"conclusion": "done"}})
            self.assertIn("challenge", model.used)
            self.assertEqual(result["status"], "finished")

    def test_auto_carries_on_inside_the_part_it_chose(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            run = Path(folder) / "r"
            replies = {"triage": {"route": "research"}, "judgement": self.YES,
                       "next_action": {"action": "finish"}, "findings": self.CLAIM,
                       "report": {"conclusion": "done"}}
            _, model = self.auto(Path(folder) / "probe", replies)  # to get a model object
            model.used, model.broken = [], "judgement"
            result, _ = self.auto(run, replies, model)
            self.assertEqual(result["status"], "paused")
            self.assertEqual(len(result["state"]["claims"]), 1)
            self.assertEqual(len(saved_state(run, "r")["claims"]), 1)
            model.used, model.broken = [], ""
            result, _ = self.auto(run, replies, model, resume=True)
            self.assertEqual(result["status"], "finished")
            self.assertEqual(model.used, ["judgement", "report"])


if __name__ == "__main__":
    unittest.main()
