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
from test_api import TOKEN, Model, TestClient, create_app

if TestClient:
    from lcf.investigation import living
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


if __name__ == "__main__":
    unittest.main()
