"""The adaptive plan's machinery, with a scripted model and an invented case.

It says nothing about how good a real model's plans are.
"""
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from lcf.dynamic import carry_forward, every_point, ours, unpacked
from lcf.llm import LLMError, Reply
from lcf.orchestrate import run_system
from lcf.policy import Actor
from lcf.store import Store
from lcf.tools import MATTER_TOOLS, Tools

ACTOR = Actor("lawyer", "O1", ("X",), can_execute=True)
CLAIM = "P1. The buyer paid nothing at all.\nP2. The price agreed was 900 rupees in total."
REPLY = "R1. The buyer paid the whole price on 3 May 2030.\nR2. The price agreed was 900 rupees in total."
NEWER = "R1. The buyer paid the whole price on 9 May 2030.\nR2. The price agreed was 900 rupees in total."


def call(name, args):
    return Reply("", [{"id": name, "name": name, "args": args}], None, 1, 1)


def task(name, stage="evidence", needs=(), uses=("documents",), priority="must", **more):
    return {"id": name, "title": f"Task {name}", "stage": stage, "instructions": f"Do {name}",
            "needs": list(needs), "capabilities": list(uses), "priority": priority, **more}


def point(statement, standing, *sources, **more):
    return {"statement": statement, "standing": standing, **more,
            "sources": [{"document_id": d, "quote": q} for d, q in sources]}


PAID = point("The reply says it paid on 3 May", "one_side", ("reply", "paid the whole price on 3 May 2030"))
PRICE = point("The price was 900 rupees", "agreed", ("claim", "The price agreed was 900 rupees"),
              ("reply", "The price agreed was 900 rupees"))
CLASH = point("Whether anything was paid", "disputed", ("claim", "The buyer paid nothing at all"),
              ("reply", "The buyer paid the whole price"))
GAP = point("The bank statement is not on file", "missing")


class Script:
    """Gives the plans in turn, the points for each task, and a brief that cites them."""
    model = "scripted-test"

    def __init__(self, *plans, points=None, reviews=None, during=None, brief=None):
        self.plans, self.points, self.reviews = list(plans), points or {}, reviews or {}
        self.during, self.brief, self.asked = during or {}, brief, []

    def generate(self, system, messages, tools, force_tool, **_):
        names, text = [t["name"] for t in tools], messages[0]["text"]
        self.asked.append(names[-1])
        if "plan_work" in names:
            self.planned_from = text
            return call("plan_work", {"understanding": "u", "scope": "moderate", "can_do": "yes",
                                      "capabilities": [], "reason": "r", **self.plans.pop(0)})
        if "write_brief" in names:
            if isinstance(self.brief, Exception):
                raise self.brief
            self.told = text
            return call("write_brief", self.brief or {"answer": "Paid? [t1.1]", "actions": []})
        name = text.split("Your step: Do ")[1].split("\n")[0]
        if act := self.during.pop(name, None):
            act()
        return call("report_step", {"findings": f"found by {name}", "status": "done",
                                    "points": self.points.get(name, []),
                                    "reviews": self.reviews.get(name, [])})


class DynamicPlan(unittest.TestCase):
    goal = "g"

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.path = Path(folder.name) / "state.db"
        self.store = Store(self.path)
        self.addCleanup(folder.cleanup)
        self.addCleanup(self.store.close)
        for name, text in (("claim", CLAIM), ("reply", REPLY)):
            self.store.add_document(doc_id=name, text=text, org="O1", matter="X")

    def go(self, client, run="r", seconds=600, calls=30):
        self.tools = Tools(self.store, ACTOR, available=MATTER_TOOLS, max_calls=40, matter="X")
        result = run_system("dynamic", self.store, self.tools, client, run_id=run, goal=self.goal,
                            max_model_calls=self.store.usage()["model_calls"] + calls,
                            deadline=time.time() + seconds)
        self.state = self.store.get_value(f"plan:{run}")
        return result

    def elsewhere(self, act):
        """A change made from outside the run, through its own connection."""
        def change():
            other = Store(self.path)
            act(other)
            other.close()
        return change

    def arrive(self, store):
        store.add_document(doc_id="reply", version="v2", supersedes="v1", text=NEWER, org="O1", matter="X")

    def waves(self):
        return [e["steps"] for e in self.store.trace() if e["type"] == "wave"]

    def points(self):
        return every_point(self.state)

    def test_a_simple_request_takes_one_task_and_no_second_writer(self):
        client = Script({"tasks": [task("a")], "scope": "simple"}, points={"a": [PRICE]})
        result = self.go(client)
        self.assertEqual(client.asked, ["plan_work", "report_step"])
        self.assertEqual(result["outcome"], "success")
        self.assertIn("para P2", result["answer"])

    def test_a_plan_without_tasks_still_gets_one_reading(self):
        client = Script({"tasks": [], "scope": "simple"})
        self.goal = "Do read"
        self.go(client)
        self.assertEqual(self.waves(), [["t1"]])
        self.assertEqual(self.state["planned_by"], "code")

    def test_an_unreadable_plan_is_sent_back_once(self):
        """In a real run a broken task list turned a full review into one quick reading."""
        self.go(Script({"tasks": "[{not json"}, {"tasks": [task("a"), task("b")]}))
        self.assertEqual(self.waves(), [["t1", "t2"]])
        self.assertNotIn("planned_by", self.state)

    def test_one_reading_is_never_passed_off_as_the_whole_job(self):
        self.goal = "Do read"
        parts = [{"asked": "the facts", "task": "a"}, {"asked": "the law", "task": "b"}]
        result = self.go(Script(*[{"tasks": "[{not json", "parts": parts}] * 2, points={"read": [PRICE]}))
        self.assertEqual(self.state["can_do"], "partly")
        self.assertIn("only read the matter's own papers", result["answer"])

    def test_a_missing_opening_quotation_mark_is_repaired(self):
        sent = json.dumps([task("a", depth="quick"), task("b")]).replace('"instructions": "Do', '"instructions": Do')
        self.assertEqual(unpacked(sent), [task("a", depth="quick"), task("b")])
        self.assertEqual(unpacked('[{"ok": true, "none": null}]'), [{"ok": True, "none": None}])

    def test_a_plan_that_leaves_out_part_of_the_request_is_sent_back_once(self):
        """In a real run the planner named the legal question and planned no research."""
        half = {"tasks": [task("a")], "parts": [{"asked": "the facts", "task": "a"}, {"asked": "the law", "task": ""}]}
        client = Script(half, {"tasks": [task("a"), task("b")]})
        self.go(client)
        self.assertIn("the law", client.planned_from)
        self.assertEqual(len(self.state["done"]), 2)

    def test_independent_tasks_run_together_and_dependent_ones_wait(self):
        self.go(Script({"tasks": [task("a"), task("b"), task("c", "check", ["a", "b"])]},
                       points={"a": [PAID], "b": [PRICE]}))
        self.assertEqual(self.waves(), [["t1", "t2"], ["t3"]])

    def test_a_circle_of_needs_still_finishes(self):
        self.go(Script({"tasks": [task("a", needs=["b"]), task("b", needs=["a"])]}, points={"a": [PAID]}))
        self.assertEqual(sorted(self.state["done"]), ["t1", "t2"])

    def test_tasks_get_only_the_tools_of_their_capabilities(self):
        self.go(Script({"tasks": [task("a", uses=["records", "made_up"])]}, points={"a": [GAP]}))
        self.assertEqual(self.state["plan"]["steps"][0]["tools"],
                         ["read_memory", "list_tasks", "read_artifacts"])

    def test_every_capability_gets_a_decision_and_a_reason(self):
        self.go(Script({"tasks": [task("a")], "capabilities": [
            {"id": "records", "decision": "reject", "reason": "Nothing saved yet"},
            {"id": "actions", "decision": "use", "reason": "Might help"}]}, points={"a": [PAID]}))
        decided = {c["id"]: c["decision"] for c in self.state["capabilities"]}
        # "use" without a task that uses it does not count as used
        self.assertEqual(decided, {"documents": "use", "records": "reject", "actions": "not_needed"})
        self.assertTrue(all(c["reason"] for c in self.state["capabilities"] if c["id"] != "documents"))

    def test_code_decides_how_far_a_point_may_be_relied_on(self):
        self.go(Script({"tasks": [task("a")]}, points={"a": [
            PRICE, point("Paid on 3 May", "agreed", ("reply", "paid the whole price on 3 May 2030")),
            point("Paid in cash", "one_side", ("reply", "the buyer handed over the cash")),
            point("Always so", "law", ("claim", "The buyer paid nothing at all"))]}))
        self.assertEqual([p["standing"] for p in self.points().values()],
                         ["agreed", "one_side", "unproved", "one_side"])

    def test_an_agreed_point_needs_its_figures_in_both_papers(self):
        self.go(Script({"tasks": [task("a")]}, points={"a": [
            point("The price was 900 rupees, due 3 May 2030", "agreed", ("claim", "The price agreed was 900 rupees"),
                  ("reply", "The price agreed was 900 rupees"))]}))
        self.assertEqual(self.points()["t1.1"]["standing"], "one_side")
        self.assertIn("Only one paper gives 3 May 2030,", self.points()["t1.1"]["why"])

    def test_a_half_copied_joined_letter_is_still_found_and_the_source_words_are_kept(self):
        self.store.add_document(doc_id="note", text="A signed certi\ufb01cate was demanded first.", org="O1", matter="X")
        self.go(Script({"tasks": [task("a")]}, points={"a": [
            point("Demanded", "one_side", ("note", "A signed certiicate was demanded"))]}))
        self.assertEqual(self.points()["t1.1"]["sources"][0]["quote"], "A signed certificate was demanded")

    def test_a_finding_reported_twice_is_kept_once(self):
        self.go(Script({"tasks": [task("a"), task("b", needs=["a"])]}, points={"a": [PAID], "b": [PAID, PRICE]}))
        self.assertEqual(list(self.points()), ["t1.1", "t2.2"])
        self.assertEqual(self.state["done"]["t2"]["repeated"], 1)

    def test_lists_sent_as_text_are_read_and_unreadable_ones_are_logged(self):
        """In a real run the model sent its points as text, and they were lost without a word."""
        self.go(Script({"tasks": json.dumps([task("a"), task("b")])},
                       points={"a": json.dumps([PAID]), "b": "[{not json"}))
        self.assertEqual(list(self.points()), ["t1.1"])
        self.assertEqual([e["field"] for e in self.store.trace() if e["type"] == "not_readable"],
                         ["points", "points"])  # sent back once, and still not readable

    def test_a_plan_made_again_before_any_work_replaces_the_old_one(self):
        self.store.set_value("offline_tools", [])
        client = Script({"tasks": [task("a"), task("b", "check", ["a"])]},
                        {"tasks": [task("c"), task("d", "check", ["c"])]},
                        points={"c": [PRICE]})
        plan = client.generate

        def during_planning(system, messages, tools, force_tool, **more):
            if "plan_work" in [t["name"] for t in tools] and len(client.plans) == 2:
                self.elsewhere(self.arrive)()
            return plan(system, messages, tools, force_tool, **more)

        client.generate = during_planning
        self.go(client)
        self.assertEqual(self.waves(), [["t3"], ["t4"]])
        self.assertEqual(self.state["put_off"], dict.fromkeys(("t1", "t2"), "Replaced by the new plan"))

    def test_whole_records_are_rescued_from_a_broken_list(self):
        whole = json.dumps([PAID, PRICE])
        self.assertEqual(unpacked(whole[:-40]), [PAID])  # cut off at the end
        broken = whole.replace("The reply says it paid", 'The "reply" says it paid')
        self.assertEqual(unpacked(broken), [PRICE])  # one record spoilt
        self.assertEqual(unpacked("[not a list"), "[not a list")

    def test_a_check_without_verdicts_is_sent_back_once_and_never_counts_as_done(self):
        plan = {"tasks": [task("a"), task("b", "check", ["a"])]}
        client = Script(plan, points={"a": [PRICE]})
        self.go(client)
        self.assertEqual(client.asked.count("report_step"), 3)  # a, b and b again
        self.assertEqual(self.state["done"]["t2"]["status"], "blocked")
        client = Script(plan, points={"a": [PRICE]},
                        reviews={"b": [{"point": "t1.1", "verdict": "holds", "reason": "r"}]})
        self.go(client, run="second")
        self.assertEqual(client.asked.count("report_step"), 2)
        self.assertEqual(self.state["done"]["t2"]["status"], "done")

    def test_points_put_in_the_wrong_place_are_still_read(self):
        """In a real run the research reported its points as its summary, and the brief had no law in it."""
        client = Script({"tasks": [task("a")]})
        client.generate = self.reporting(client, {"findings": json.dumps([PAID, PRICE]), "status": "done"})
        result = self.go(client)
        self.assertEqual(list(self.points()), ["t1.1", "t1.2"])
        self.assertTrue(result["answer"].startswith(PAID["statement"]))

    def test_a_task_that_shows_nothing_is_sent_back_once_and_never_counts_as_done(self):
        client = Script({"tasks": [task("a")]})
        self.go(client)
        self.assertEqual(client.asked.count("report_step"), 2)
        self.assertEqual(self.state["done"]["t1"]["status"], "blocked")

    @staticmethod
    def reporting(client, report):
        plan = client.generate

        def generate(system, messages, tools, force_tool, **more):
            if "report_step" in [t["name"] for t in tools]:
                return call("report_step", report)
            return plan(system, messages, tools, force_tool, **more)
        return generate

    def test_a_check_waits_for_every_other_task(self):
        """In a real run the check looked at the facts only, and an error in the law was missed."""
        self.go(Script({"tasks": [task("a"), task("b"), task("c", "check", ["a"])]}))
        self.assertEqual(self.waves(), [["t1", "t2"], ["t3"]])

    def test_a_date_or_reference_from_the_matter_is_noticed_in_a_point_of_law(self):
        self.go(Script({"tasks": [task("a")]}))
        self.assertEqual(ours("The deed of 3 May 2030 is void", self.tools), "3 May 2030")
        self.assertEqual(ours("Under Section 11 a bare plea fails, (2009) 1 SCC 267", self.tools), "")

    def test_the_brief_says_when_its_check_did_not_finish(self):
        plan = {"tasks": [task("a"), task("b", "check", ["a"])]}
        holds = {"b": [{"point": "t1.1", "verdict": "holds", "reason": "r"}]}
        self.assertIn("Not yet double-checked", self.go(Script(plan, points={"a": [PRICE]}))["answer"])
        self.assertNotIn("Not yet double-checked",
                         self.go(Script(plan, points={"a": [PRICE]}, reviews=holds), run="r2")["answer"])

    def test_the_planner_and_writer_know_who_the_client_is(self):
        self.store.set_value("client", "Buyer Limited")
        client = Script({"tasks": [task("a"), task("b")]}, points={"a": [PRICE], "b": [CLASH]})
        self.go(client)
        self.assertIn("We act for: Buyer Limited", client.planned_from)
        self.assertIn("We act for: Buyer Limited", client.told)
        self.assertIn('claim is headed "P1. The buyer paid nothing at all."', client.told)

    def test_research_always_gets_enough_calls_to_open_a_judgment(self):
        from lcf.dynamic import DynamicRun
        state = {"capabilities": [{"id": "judgments", "ready": True, "tools": ["search_judgments", "read_judgment"]}],
                 "plan": {"steps": []}, "put_off": {}, "postponed": [], "rounds": 0}
        steps = DynamicRun.tasks(None, {"tasks": [task("a", "law", uses=["judgments"], depth="quick")]}, state)
        self.assertEqual(steps[0]["depth"], "thorough")

    def test_a_new_version_breaks_only_what_it_changes(self):
        client = Script({"tasks": [task("a"), task("b", needs=["a"])]},
                        {"tasks": [task("again", replaces="t1")]},
                        points={"a": [PAID, PRICE, CLASH, GAP], "b": [], "again": [
                            point("Paid on 9 May", "one_side", ("reply", "paid the whole price on 9 May 2030"))]},
                        reviews={"again": [{"point": "t1.3", "verdict": "holds", "reason": "still denied"}]},
                        during={"b": self.elsewhere(self.arrive)},
                        brief={"answer": "New date [t3.1], old date [t1.1], price [t1.2]", "actions": []})
        result = self.go(client)
        now = {k: p["now"] for k, p in self.points().items()}
        self.assertEqual(now, {"t1.1": "invalid", "t1.2": "valid", "t1.3": "valid", "t1.4": "reconsider",
                               "t3.1": "valid"})
        self.assertEqual(self.state["plan"]["steps"][-1]["replaces"], "t1")
        self.assertIn("New date [1], old date , price [2]", result["answer"])  # a dead point is not cited
        self.assertEqual(self.points()["t1.2"]["sources"][1]["version"], "v2")

    def test_the_old_task_is_redone_even_if_the_new_plan_forgets_it(self):
        self.go(Script({"tasks": [task("a"), task("b", needs=["a"])]}, {"tasks": []}, points={"a": [PAID]},
                       during={"b": self.elsewhere(self.arrive)}))
        self.assertEqual(self.state["plan"]["steps"][-1]["replaces"], "t1")

    def test_finished_work_is_carried_into_a_later_run(self):
        self.go(Script({"tasks": [task("a"), task("b")]}, points={"a": [PAID], "b": [PRICE]}))
        self.arrive(self.store)
        self.store.set_value("carry:r2", "r")
        client = Script({"tasks": [task("again", replaces="t1")]}, points={"again": [PAID]})
        self.go(client, run="r2")
        self.assertEqual(client.asked, ["plan_work", "report_step", "write_brief"])
        self.assertEqual(self.points()["t1.1"]["now"], "invalid")
        self.assertEqual(self.points()["t2.1"]["now"], "valid")
        self.assertEqual(self.state["carried"], ["t1", "t2"])

    def test_a_resource_lost_during_the_work_is_planned_around(self):
        lose = self.elsewhere(lambda s: s.set_value("offline_tools", ["read_memory", "list_tasks",
                                                                      "read_artifacts"]))
        self.go(Script({"tasks": [task("a"), task("b", needs=["a"], uses=["records"])]}, {"tasks": []},
                       points={"a": [PAID]}, during={"a": lose}))
        self.assertEqual(self.state["put_off"], {"t2": "What it needs is not available"})
        self.assertEqual({c["id"]: c["decision"] for c in self.state["capabilities"]}["records"], "unavailable")
        self.assertIn("error", self.tools.call("read_memory", {}))

    def test_a_shorter_deadline_puts_off_what_is_not_essential(self):
        hurry = self.elsewhere(lambda s: s.set_value("hurry:r", time.time() + 100))
        client = Script({"tasks": [task("a"), task("b", needs=["a"]), task("c", needs=["a"], priority="could")]},
                        points={"a": [PAID]}, during={"a": hurry})
        self.go(client)
        self.assertEqual(sorted(self.state["done"]), ["t1", "t2"])
        self.assertEqual(self.state["put_off"], {"t3": "Put off to finish in time"})
        self.assertEqual(client.asked.count("plan_work"), 1)  # decided by rule, not by the model
        self.assertIn("Not done, say so: Task c", client.told)

    def test_an_unsupported_request_is_declined_without_any_work(self):
        client = Script({"tasks": [task("a")], "can_do": "no", "message": "I can only work on this matter."})
        result = self.go(client)
        self.assertEqual((result["outcome"], result["answer"]), ("abstained", "I can only work on this matter."))
        self.assertEqual(client.asked, ["plan_work"])

    def test_findings_survive_when_the_brief_cannot_be_written(self):
        result = self.go(Script({"tasks": [task("a"), task("b")]}, points={"a": [PAID]},
                                brief=LLMError("down", retry=False)))
        self.assertEqual(result["outcome"], "failed")
        self.assertIn("paid on 3 May", result["answer"])

    def test_the_brief_and_plan_are_kept_for_later_work(self):
        result = self.go(Script({"tasks": [task("a"), task("b")]}, points={"a": [PAID, GAP]}))
        carry_forward(self.tools, result, self.state)
        saved = self.store.records("artifacts", ACTOR)
        self.assertEqual(saved["preliminary_brief"]["sources"], ["reply:v1"])
        self.assertEqual(saved["execution_plan"]["value"]["still_needed"], ["The bank statement is not on file"])


if __name__ == "__main__":
    unittest.main()
