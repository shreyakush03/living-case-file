"""The orchestrator's machinery, with a scripted model. Says nothing about real model quality."""
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from lcf.llm import Reply
from lcf.agents import AGENTS, narrowed, team_for
from lcf.orchestrate import SYSTEMS, check_assignments, next_wave, run_system, step
from lcf.policy import Actor
from lcf.store import Store
from lcf.tools import MATTER_TOOLS, Tools

ACTOR = Actor("lawyer", "O1", ("A",), can_execute=True)


class Planner:
    """Calls two agents, then the reviewer only if news arrived, then stops."""
    model = "scripted-test"

    def __init__(self, on_first_step=None, depth="thorough", revise=0):
        self.on_first_step = on_first_step
        self.depth = depth
        self.revise, self.verdicts = revise, 0
        self.lock = threading.Lock()

    def generate(self, system, messages, tools, force_tool, **_):
        names = [t["name"] for t in tools]
        if "choose_route" in names:
            return call("choose_route", {"route": "file_update", "reason": "test"})
        if "delegate" in names:
            text = messages[0]["text"]
            if "- facts_team" in text:
                team = ["facts_team"]
            elif "Reports so far" not in text:
                team = ["document_analyst", "records_clerk", "made_up_agent"]
            elif "New information" in text and "reviewer" not in text.split("Reports so far")[1]:
                team = ["reviewer"]
            else:
                team = []
            return call("delegate", {"reason": "test", "assignments": [
                {"agent": a, "task": a, "depth": self.depth} for a in team]})
        report = next((t for t in tools if t["name"] == "report_step"), None)
        if report and "verdict" in report["parameters"]["properties"]:
            self.verdicts += 1
            return call("report_step", {"findings": "cite the order", "status": "done",
                                        "verdict": "accept" if self.verdicts > self.revise else "revise"})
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
        for system in [s for s in SYSTEMS if s != "dynamic"]:  # that one: test_dynamic_plan.py
            self.store.set_value("plan:r", None)
            self.store.set_value("result", None)
            self.store.db.execute("DELETE FROM messages")
            self.store.db.execute("DELETE FROM model_calls")
            self.store.db.commit()
            self.assertEqual(self.go(system, Planner())["outcome"], "success", system)

    def test_agents_run_together_with_only_their_own_tools(self):
        self.go("orchestrator", Planner())
        self.assertEqual(self.events("wave")[0]["steps"], ["document_analyst", "records_clerk"])
        analyst = self.events("plan")[0]["steps"][0]
        self.assertEqual(analyst["tools"], ["list_documents", "search_documents", "read_document"])

    def test_new_information_brings_in_another_agent(self):
        client = Planner(on_first_step=lambda: self.notify())
        self.go("orchestrator", client)
        self.assertEqual(len(self.events("replanned")), 1)
        self.assertIn("reviewer", [e["step"] for e in self.events("step_finished")])

    def notify(self):
        other = Store(self.path)  # a second connection, as a delivery from outside would use
        other.notify("A new document has arrived.")
        other.close()

    def test_information_given_during_the_run_replans(self):
        tools = Tools(self.store, ACTOR, available=MATTER_TOOLS, max_calls=40, matter="A")
        run_system("orchestrator", self.store, tools, Planner(), run_id="r", goal="g",
                   max_model_calls=20, deadline=time.time() + 120,
                   arrival=lambda store: store.notify("A new document has arrived."))
        self.assertEqual(len(self.events("replanned")), 1)

    def test_a_document_named_with_its_version_opens(self):
        tools = Tools(self.store, ACTOR, available=MATTER_TOOLS, max_calls=40, matter="A")
        self.assertIn("text", tools.call("read_document", {"document_id": "order:v1"}))

    def test_badly_formed_arguments_come_back_as_an_error(self):
        """A real run ended here: the model sent facts as text and the whole comparison stopped."""
        tools = Tools(self.store, ACTOR, available=MATTER_TOOLS, max_calls=40, matter="A")
        answer = tools.call("submit_result", {"outcome": "success", "facts": "none", "answer": "Done",
                                              "evidence_ids": []})
        self.assertIn("Wrong arguments", answer["error"])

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
        run_system("orchestrator", self.store, tools, Planner(depth="quick"), run_id="r", goal="g",
                   max_model_calls=20, deadline=time.time() + 120, quick_client=Quick())
        self.assertEqual({e["model"] for e in self.events("model_chosen")}, {"light"})

    def test_a_small_budget_falls_back_to_one_agent(self):
        self.go("orchestrator", Planner(), calls=5)
        self.assertEqual(len(self.events("system_changed")), 1)

    def test_a_step_that_writes_runs_alone(self):
        steps = [step("w", "", ["write_memory"]), step("x", "", ["apply_action"])]
        self.assertEqual([s["id"] for s in next_wave(steps, set())], ["w"])

    def test_a_repeated_agent_gets_its_own_name_and_the_limit_holds(self):
        steps = check_assignments([{"agent": "reviewer", "task": "t"}] * 20, AGENTS, ["reviewer"])
        self.assertEqual(steps[0]["id"], "reviewer_again1")
        self.assertEqual(len(steps), 7)

    def order(self, system, client):
        self.go(system, client)
        return [e["step"] for e in self.events("step_finished")]

    def test_sequential_agents_run_one_at_a_time(self):
        self.go("sequential", Planner())
        self.assertFalse(any(e["together"] for e in self.events("wave")))

    def test_parallel_agents_run_together(self):
        self.go("parallel", Planner())
        self.assertEqual(self.events("wave")[0]["steps"],
                         ["document_analyst", "records_clerk", "client_coordinator"])

    def test_router_calls_only_the_agents_of_its_route(self):
        self.assertEqual(self.order("router", Planner()), ["document_analyst", "records_clerk"])
        self.assertEqual(self.events("plan")[0]["route"], "file_update")

    def test_evaluator_sends_the_draft_back_until_accepted(self):
        self.assertEqual(self.order("evaluator", Planner(revise=1)),
                         ["drafter", "reviewer", "drafter_again1", "reviewer_again1"])

    def test_evaluator_stops_revising_at_its_limit(self):
        steps = self.order("evaluator", Planner(revise=99))
        self.assertLessEqual(sum(n.startswith("drafter") for n in steps), 3)

    def test_team_lead_sums_up_its_own_agents(self):
        self.assertEqual(self.order("hierarchical", Planner()),
                         ["document_analyst", "records_clerk"])
        self.assertEqual(self.events("team_summary")[0]["team"], "facts_team")

    def test_a_client_gets_no_agent_that_acts_or_saves(self):
        client = Actor("meera", "O1", ("A",), ("matter_shared",))
        team = team_for(client, MATTER_TOOLS + ("write_artifact",))
        self.assertNotIn("action_officer", team)
        self.assertFalse({"write_memory", "write_artifact", "prepare_action", "apply_action"}
                         & {t for a in team.values() for t in a["tools"]})

    def test_client_coordinator_never_sees_internal_material(self):
        self.store.add_document(doc_id="memo", text="Internal view", org="O1", matter="A",
                                visibility="team_internal")
        actor = narrowed(ACTOR, "client_coordinator")
        self.assertEqual([d["doc_id"] for d in self.store.documents(actor)], ["order"])
        self.assertEqual(narrowed(ACTOR, "reviewer"), ACTOR)
        self.go("parallel", Planner())
        shown = json.dumps(self.store.messages("r:client_coordinator"))
        self.assertIn("order", shown)
        self.assertNotIn("memo", shown)


class Harder(unittest.TestCase):
    def test_hard_checks_want_the_clash_and_the_certificate(self):
        from evals import patterns_eval as e
        weak = "Certificate: evidence of pressure is missing. Next steps: the lead reviews."
        strong = ("Horizon says it paid on 28 March, before the certificate of 29 March: these "
                  "conflict. Ask for a copy of the signed certificate. Next steps: Arjun, today.")
        needs = ("facts", "law")
        self.assertFalse(e.strict_checks(needs, weak)["asks_for_the_certificate"])
        self.assertFalse(e.strict_checks(needs, weak)["points_out_the_date_clash"])
        found = e.strict_checks(needs, strong)
        self.assertTrue(found["asks_for_the_certificate"] and found["points_out_the_date_clash"]
                        and found["names_a_team_member"])

    def test_the_new_document_arrives_once_and_only_after_the_reply_is_read(self):
        import threading

        from evals import patterns_eval as e

        class Client:
            model = "x"

            def generate(self, *args, **kwargs):
                return "reply"

        delivered = []
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(e, "deliver", lambda store, data_root, wanted: delivered.extend(wanted)):
            wrapped = e.Arriving(Client(), Path(folder) / "state.db", ("doc", "v2"),
                                 {"lock": threading.Lock(), "arrived": False})
            wrapped.generate("system", [{"text": "nothing read yet"}])
            self.assertEqual(delivered, [])
            wrapped.generate("system", [{"text": "TXN-CEDAR-17"}])
            wrapped.generate("system", [{"text": "TXN-CEDAR-17"}])
            self.assertEqual(delivered, [("doc", "v2")])
            self.assertEqual(wrapped.model, "x")


if __name__ == "__main__":
    unittest.main()
