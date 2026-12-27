"""The API: access, duplicates, events and resume, with a scripted model."""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from lcf.config import DATA_ROOT

try:
    from fastapi.testclient import TestClient

    from api.main import create_app, post_event
    from lcf.investigation.runner import second_reader
except ImportError:
    TestClient = None

from lcf.llm import LLMError, Reply
from lcf.policy import Actor

TOKEN = "test-token-0123456789"


class Model:
    """Makes one claim by quoting the first passage it is shown."""
    model = "scripted-test"

    def __init__(self):
        self.fail = 0

    def generate(self, tools, messages, **_):
        name, prompt = tools[0]["name"], messages[0]["text"]
        if name == "judgement" and self.fail:
            self.fail -= 1
            raise LLMError("HTTP 429: per day", False)
        answer = {
            "issues": {"legal_issues": ["l"], "factual_issues": []},
            "plan": {"enquiries": []},
            "judgement": {"supports": "yes", "context_changes_it": False, "goes_too_far": False,
                          "reason": "r", "contrary_passage": 0},
            "report": {"conclusion": "done"},
        }.get(name)
        if name == "findings":
            lines = prompt.split("Passages:\n", 1)[1].split("\n")
            start = next(i for i, line in enumerate(lines) if line.startswith("[sc-"))
            quote = " ".join(" ".join(lines[start + 1:start + 8]).split()[1:13])
            answer = {"conclusion": "c", "claims": [
                {"claim": "certificate", "kind": "court_holding",
                 "evidence_id": lines[start].split("]")[0][1:], "quote": quote}]}
        return Reply("", [{"id": name, "name": name, "args": answer}], None, 1, 1)


@unittest.skipUnless(TestClient and (DATA_ROOT / "research/questions.jsonl").exists(),
                     "needs fastapi and the assignment data")
class Api(unittest.TestCase):
    def setUp(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        self.folder = Path(folder)
        old = os.environ.get("LCF_API_TOKEN")
        os.environ["LCF_API_TOKEN"] = TOKEN
        from_file = mock.patch("lcf.config._from_file", set())  # .env must not replace the test's token
        from_file.start()
        self.addCleanup(from_file.stop)
        self.addCleanup(lambda: os.environ.update(LCF_API_TOKEN=old or ""))
        self.model, self.events = Model(), []
        app = create_app(self.folder, lambda: self.model,
                         lambda event: self.events.append(event) or True)
        self.client = TestClient(app, headers={"X-API-Token": TOKEN})
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def start(self, **extra):
        return self.client.post("/investigations", json={
            "actor_id": "arjun", "question_id": "R02", "strategy": "retrieve_verify", **extra})

    def wait(self, investigation_id, actor="arjun"):
        for _ in range(600):
            found = self.client.get(f"/investigations/{investigation_id}",
                                    params={"actor_id": actor}).json()
            if found["status"] not in ("queued", "running"):
                return found
            time.sleep(0.05)
        self.fail("the run did not end")

    def test_a_run_finishes_and_its_result_trace_and_event_can_be_read(self):
        investigation_id = self.start().json()["investigation_id"]
        self.assertEqual(self.wait(investigation_id)["status"], "finished")
        url = f"/investigations/{investigation_id}"
        result = self.client.get(url + "/result", params={"actor_id": "arjun"}).json()
        self.assertEqual(result["claims"][0]["status"], "supported")
        self.assertTrue(self.client.get(url + "/trace", params={"actor_id": "arjun"}).json()["trace"])
        self.assertEqual([e["type"] for e in self.events], ["investigation.finished"])
        self.assertNotIn("certificate", json.dumps(self.events))

    def test_no_token_bad_input_and_the_wrong_person_are_refused(self):
        self.assertEqual(self.client.get("/events", headers={"X-API-Token": "no"}).status_code, 401)
        self.assertEqual(self.client.get("/health", headers={"X-API-Token": ""}).status_code, 200)
        self.assertEqual(self.start(question="and a second question").status_code, 422)
        self.assertEqual(self.start(budget={"model_calls": 999}).status_code, 422)
        self.assertEqual(self.start(actor_id="nobody").status_code, 403)
        investigation_id = self.start().json()["investigation_id"]
        self.wait(investigation_id)
        people = json.loads((DATA_ROOT / "story/characters.json").read_text())["characters"]
        outsiders = [p["actor_id"] for p in people
                     if "A" not in p["allowed_matters"]
                     or "team_internal" not in p["allowed_visibility"]]
        self.assertTrue(outsiders)
        for actor in outsiders:
            response = self.client.get(f"/investigations/{investigation_id}/result",
                                       params={"actor_id": actor})
            self.assertEqual(response.status_code, 404, actor)

    def test_the_same_request_runs_once(self):
        first = self.start(request_key="k1").json()
        second = self.start(request_key="k1").json()
        self.assertEqual(second["investigation_id"], first["investigation_id"])
        self.assertTrue(second["duplicate"])
        self.assertEqual(self.start(request_key="k1", strategy="react").status_code, 409)

    def test_pressing_the_button_twice_does_not_queue_a_second_run(self):
        self.model.fail = 1  # leaves the first run paused, so still open
        first = self.start(request_key="a").json()
        second = self.start(request_key="b").json()
        self.assertEqual(second["investigation_id"], first["investigation_id"])
        self.assertTrue(second["duplicate"])

    def test_a_stopped_run_ends_and_never_comes_back(self):
        self.model.fail = 1
        investigation_id = self.start().json()["investigation_id"]
        self.assertEqual(self.wait(investigation_id)["status"], "paused")
        url = f"/investigations/{investigation_id}"
        self.assertEqual(self.client.post(url + "/stop", json={"actor_id": "farah"}).status_code,
                         404)
        self.assertEqual(self.client.post(url + "/stop", json={"actor_id": "arjun"}).status_code,
                         200)
        self.assertEqual(self.client.post(url + "/resume", json={"actor_id": "arjun"})
                         .status_code, 409)
        self.assertEqual(self.wait(investigation_id)["status"], "stopped")

    def test_stopping_while_the_model_is_answering_ends_the_run(self):
        answer, seen = self.model.generate, []

        def stop_first(tools, messages, **more):
            if not seen:
                seen.append(self.client.post(f"/investigations/{self.run_id()}/stop",
                                             json={"actor_id": "arjun"}).status_code)
            return answer(tools, messages, **more)

        self.model.generate = stop_first
        investigation_id = self.start().json()["investigation_id"]
        self.assertEqual(self.wait(investigation_id)["status"], "stopped")
        time.sleep(0.5)
        self.assertEqual(seen, [200])
        self.assertEqual(self.events, [])

    def run_id(self):
        return self.client.get("/investigations", params={"actor_id": "arjun"}).json()[
            "investigations"][0]["investigation_id"]

    def test_a_quota_stop_is_reported_and_resumed(self):
        self.model.fail = 1
        investigation_id = self.start().json()["investigation_id"]
        self.assertEqual(self.wait(investigation_id)["status"], "paused")
        url = f"/investigations/{investigation_id}/resume"
        self.assertEqual(self.client.post(url, json={"actor_id": "arjun", "answer": "x"})
                         .status_code, 422)
        self.assertEqual(self.client.post(url, json={"actor_id": "arjun"}).status_code, 202)
        self.assertEqual(self.wait(investigation_id)["status"], "finished")
        self.assertEqual(self.client.post(url, json={"actor_id": "arjun"}).status_code, 409)


@unittest.skipUnless(TestClient and (DATA_ROOT / "research/reference_evidence.json").exists(),
                     "needs fastapi and the assignment data")
class Benchmarking(unittest.TestCase):
    def test_a_run_is_scored_through_the_api_without_exposing_the_reference(self):
        from test_evaluator import Scripted
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder, \
                mock.patch("lcf.config._from_file", set()), \
                mock.patch.dict(os.environ, {"LCF_API_TOKEN": TOKEN}):
            app = create_app(Path(folder), Scripted, lambda event: True)
            with TestClient(app, headers={"X-API-Token": TOKEN}) as client:
                body = {"strategy": "retrieve_verify", "question_id": "R01", "profile": "plain"}
                self.assertEqual(client.post("/benchmarks/runs", json=body,
                                             headers={"X-API-Token": "no"}).status_code, 401)
                self.assertEqual(client.post("/benchmarks/runs",
                                             json={**body, "question_id": "R03"}).status_code, 422)
                key = client.post("/benchmarks/runs", json=body).json()["key"]
                for _ in range(200):
                    run = client.get(f"/benchmarks/runs/{key}").json()
                    if run["status"] not in ("queued", "running"):
                        break
                    time.sleep(0.05)
                self.assertEqual(run["status"], "finished", run)
                timed = client.post(f"/benchmarks/runs/{key}/time", json={"seconds": 100}).json()
                self.assertGreater(timed["orchestration_seconds"], 0)
                summary = client.get("/benchmarks/summary")
                self.assertEqual(summary.json()["finished"], 1)
                reference = json.loads((DATA_ROOT / "research/reference_evidence.json")
                                       .read_text(encoding="utf-8"))
                for item in reference["questions"][0]["checked_claims"]:
                    self.assertNotIn(item["claim"], summary.text)


@unittest.skipUnless(TestClient, "needs fastapi")
class Safety(unittest.TestCase):
    def test_the_challenger_reads_no_more_than_the_requester(self):
        kavya = Actor("kavya", "firm", ("matter-a",),
                      ("matter_shared", "team_internal", "lawyer_private"))
        client = Actor("client", "firm", ("matter-a",), ("matter_shared",))
        self.assertEqual(second_reader(kavya, client).allowed_visibility, ("matter_shared",))

    def test_events_are_never_sent_off_this_computer(self):
        os.environ["LCF_N8N_WEBHOOK"] = "http://example.com/hook"
        self.addCleanup(os.environ.pop, "LCF_N8N_WEBHOOK", None)
        self.assertFalse(post_event({"event_id": 1}))


if __name__ == "__main__":
    unittest.main()
