"""The orchestrator's machinery, with a scripted model. Says nothing about real model quality."""
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from lcf.llm import Reply
from lcf.orchestrate import SYSTEMS, check_assignments, next_wave, run_system, step
from lcf.policy import Actor
from lcf.store import Store
from lcf.tools import MATTER_TOOLS, Tools

ACTOR = Actor("lawyer", "O1", ("A",), can_execute=True)


class Planner:
    """Calls two agents, then the reviewer only if news arrived, then stops."""
    model = "scripted-test"

    def __init__(self, on_first_step=None, depth="thorough"):
        self.on_first_step = on_first_step
        self.depth = depth
        self.lock = threading.Lock()

    def generate(self, system, messages, tools, force_tool, **_):
        names = [t["name"] for t in tools]
        if "delegate" in names:
            text = messages[0]["text"]
            if "Reports so far" not in text:
                team = ["document_analyst", "records_clerk", "made_up_agent"]
            elif "New information" in text and "reviewer" not in text.split("Reports so far")[1]:
                team = ["reviewer"]
            else:
                team = []
            return call("delegate", {"reason": "test", "assignments": [
                {"agent": a, "task": a, "depth": self.depth} for a in team]})
        if "report_step" in names:
            with self.lock:
                if self.on_first_step:
                    self.on_first_step()
                    self.on_first_step = None
            return call("report_step", {"findings": "read", "status": "done"})
        return call("submit_result", {"outcome": "success", "facts": {}, "evidence_ids": [],
                                      "answer": "Done"})


def call(name, args):
    return Reply("", [{"id": name, "name": name, "args": args}], None, 1, 1)


class Orchestration(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.path = Path(folder.name) / "state.db"
        self.store = Store(self.path)
        self.addCleanup(folder.cleanup)
        self.addCleanup(self.store.close)
        self.store.add_document(doc_id="order", text="Hearing 2030-01-05", org="O1", matter="A")

    def go(self, system, client, calls=20):
        tools = Tools(self.store, ACTOR, available=MATTER_TOOLS, max_calls=40, matter="A")
        return run_system(system, self.store, tools, client, run_id="r", goal="g",
                   max_model_calls=calls, deadline=time.time() + 120)

    def events(self, kind):
        return [e for e in self.store.trace() if e["type"] == kind]

    def test_every_system_finishes(self):
        for system in SYSTEMS:
            self.store.set_value("plan:r", None)
            self.store.set_value("result", None)
            self.store.db.execute("DELETE FROM messages")
            self.store.db.execute("DELETE FROM model_calls")
            self.store.db.commit()
            self.assertEqual(self.go(system, Planner())["outcome"], "success", system)

    def test_agents_run_together_with_only_their_own_tools(self):
        self.go("adaptive", Planner())
        self.assertEqual(self.events("wave")[0]["steps"], ["document_analyst", "records_clerk"])
        analyst = self.events("plan")[0]["steps"][0]
        self.assertEqual(analyst["tools"], ["list_documents", "search_documents", "read_document"])

    def test_new_information_brings_in_another_agent(self):
        client = Planner(on_first_step=lambda: self.notify())
        self.go("adaptive", client)
        self.assertEqual(len(self.events("replanned")), 1)
        self.assertIn("reviewer", [e["step"] for e in self.events("step_finished")])

    def notify(self):
        other = Store(self.path)  # a second connection, as a delivery from outside would use
        other.notify("A new document has arrived.")
        other.close()

    def test_information_given_during_the_run_replans(self):
        tools = Tools(self.store, ACTOR, available=MATTER_TOOLS, max_calls=40, matter="A")
        run_system("adaptive", self.store, tools, Planner(), run_id="r", goal="g",
                   max_model_calls=20, deadline=time.time() + 120,
                   arrival=lambda store: store.notify("A new document has arrived."))
        self.assertEqual(len(self.events("replanned")), 1)

    def test_a_document_named_with_its_version_opens(self):
        tools = Tools(self.store, ACTOR, available=MATTER_TOOLS, max_calls=40, matter="A")
        self.assertIn("text", tools.call("read_document", {"document_id": "order:v1"}))

    def test_evidence_named_with_a_version_is_kept(self):
        tools = Tools(self.store, ACTOR, available=MATTER_TOOLS, max_calls=40, matter="A")
        tools.call("read_document", {"document_id": "order"})
        tools.call("submit_result", {"outcome": "success", "facts": {}, "answer": "Done",
                                     "evidence_ids": ["order:v1"]})
        self.assertEqual(self.store.get_value("result")["evidence_ids"], ["order"])

    def test_quick_steps_use_the_lighter_model(self):
        class Quick(Planner):
            model = "light"

            def generate(self, system, messages, tools, force_tool, **_):
                return call("report_step", {"findings": "f", "status": "done"})

        tools = Tools(self.store, ACTOR, available=MATTER_TOOLS, max_calls=40, matter="A")
        run_system("adaptive", self.store, tools, Planner(depth="quick"), run_id="r", goal="g",
                   max_model_calls=20, deadline=time.time() + 120, quick_client=Quick())
        self.assertEqual({e["model"] for e in self.events("model_chosen")}, {"light"})

    def test_a_small_budget_falls_back_to_one_agent(self):
        self.go("adaptive", Planner(), calls=5)
        self.assertEqual(len(self.events("system_changed")), 1)

    def test_a_step_that_writes_runs_alone(self):
        steps = [step("w", "", ["write_memory"]), step("x", "", ["apply_action"])]
        self.assertEqual([s["id"] for s in next_wave(steps, set())], ["w"])

    def test_a_repeated_agent_gets_its_own_name_and_the_limit_holds(self):
        steps = check_assignments([{"agent": "reviewer", "task": "t"}] * 20, [], ["reviewer"])
        self.assertEqual(steps[0]["id"], "reviewer_again1")
        self.assertEqual(len(steps), 7)


if __name__ == "__main__":
    unittest.main()
