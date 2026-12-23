"""Memory rules, checked without a model."""
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["LCF_SEARCH"] = "keywords"  # tests do not download the search model
from lcf import memory
from lcf.loop import run_with_memory
from lcf.policy import Actor
from lcf.store import Store
from lcf.tools import MATTER_TOOLS, Tools

LEAD = Actor("lead", "O1", ("A",), can_approve=True, can_execute=True)
CLIENT = Actor("client", "O1", ("A",), ("matter_shared",))
OTHER = Actor("other", "O1", ("B",))


class Memory(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.store = Store(Path(folder.name) / "state.db")
        self.addCleanup(folder.cleanup)
        self.addCleanup(self.store.close)
        self.store.add_document(doc_id="reply", text="Paid 28 March", org="O1", matter="A")
        self.fact("paid_on", "28 March", ["reply:v1"])
        self.fact("amount", "480000", ["session"])

    def fact(self, key, value, sources, visibility="team_internal"):
        self.store.put("memory", key, value, org="O1", matter="A", visibility=visibility,
                       sources=sources)

    def correct(self):
        self.store.add_document(doc_id="reply", version="v2", text="Paid 30 March", org="O1",
                                matter="A")

    def test_a_correction_marks_only_what_rested_on_it(self):
        self.assertEqual(memory.ripple(self.store, LEAD), [])
        self.correct()
        self.assertEqual([i["id"] for i in memory.ripple(self.store, LEAD)], ["paid_on"])
        block, _ = memory.context(self.store, LEAD, "payment", "casefile")
        self.assertIn("Recheck paid_on", block)
        self.assertNotIn("28 March", block)
        self.assertIn("480000", block)

    def test_no_strategy_shows_team_or_other_matter_work_to_outsiders(self):
        memory.remember(self.store, LEAD, "A", "payment?", {"answer": "secret plan"}, [])
        for strategy in memory.STRATEGIES:
            for person in (CLIENT, OTHER):
                block, _ = memory.context(self.store, person, "payment secret", strategy)
                self.assertNotIn("secret", block, (strategy, person.actor_id))

    def test_recent_history_keeps_two_exchanges(self):
        for n in range(4):
            memory.remember(self.store, LEAD, "A", f"question {n}", {"answer": "a"}, [])
        block, stats = memory.context(self.store, LEAD, "question", "recent")
        self.assertEqual(stats["items"], 2)
        self.assertNotIn("question 0", block)

    def test_a_mistake_becomes_a_lesson_without_case_facts(self):
        events = [{"type": "evidence_dropped", "ids": ["reply"]}]
        memory.remember(self.store, LEAD, "A", "q", {"answer": "28 March"}, events)
        saved = memory.lessons(self.store)
        self.assertEqual(list(saved), ["evidence_dropped"])
        self.assertNotIn("28 March", str(saved))

    def test_private_facts_mark_the_request_private(self):
        self.fact("strategy", "settle", ["session"], "lawyer_private")
        _, stats = memory.context(self.store, LEAD, "settle", "casefile")
        self.assertTrue(stats["private"])

    def test_a_private_note_is_held_back_and_cannot_be_overwritten(self):
        self.fact("note", "settle low", ["seeded private lawyer record"], "lawyer_private")
        block, stats = memory.context(self.store, LEAD, "settle", "casefile")
        self.assertNotIn("settle low", block)
        self.assertFalse(stats["private"])
        tools = Tools(self.store, LEAD, available=MATTER_TOOLS, max_calls=40, matter="A")
        self.assertNotIn("settle low", str(tools.call("read_memory", {})))
        self.assertIn("error", tools.call("write_memory", {"key": "note", "value": "x",
                                                           "source_id": "session"}))
        self.assertNotIn("settle low", str(tools.call("read_memory", {"private": True})))
        self.store.log("started", goal="What is in the private note?")
        self.assertIn("settle low", str(tools.call("read_memory", {"private": True})))

    def test_an_invented_citation_is_flagged(self):
        tools = Tools(self.store, LEAD, available=MATTER_TOOLS, max_calls=40, matter="A")
        tools.call("submit_result", {"outcome": "success", "facts": {}, "evidence_ids": [],
                                     "answer": "See (2011) 2 SCC 400.", "extra": 1})
        self.assertIn("check them before use", self.store.get_value("result")["answer"])

    def test_a_clean_success_keeps_tool_order_and_opened_judgments(self):
        events = [{"type": "tool_call", "tool": "search_judgments"},
                  {"type": "tool_call", "tool": "read_judgment"},
                  {"type": "tool_result", "tool": "read_judgment", "status": "ok",
                   "output": {"document_id": "sc-1", "title": "A v B"}}]
        memory.remember(self.store, LEAD, "A", "research the point",
                        {"answer": "x", "outcome": "success"}, events)
        block, _ = memory.context(self.store, LEAD, "investigate again", "casefile")
        self.assertIn("search_judgments, read_judgment", block)
        self.assertIn("Opened before: A v B (sc-1)", block)
        outsider, _ = memory.context(self.store, CLIENT, "investigate again", "casefile")
        self.assertNotIn("sc-1", outsider)

    def test_delete_removes_one_fact_only(self):
        self.assertFalse(memory.delete(self.store, CLIENT, "paid_on"))
        self.assertTrue(memory.delete(self.store, LEAD, "paid_on"))
        self.assertEqual(list(self.store.records("memory", LEAD)), ["amount"])

    def test_an_error_becomes_a_rule_for_the_agent_that_made_it(self):
        events = [{"type": "tool_result", "tool": "write_memory", "status": "error",
                   "agent": "records_clerk",
                   "output": {"error": "reply:v1 was superseded by reply:v2. Use 480000 Aster"}}]
        seen = []

        def reflect(tool, agent, error):
            seen.append((tool, agent, error))
            return "If a source has been replaced, save facts from the current version."

        memory.learn(self.store, "q", {"outcome": "success"}, events, reflect)
        self.assertEqual(seen[0][:2], ("write_memory", "records_clerk"))
        for secret in ("reply", "480000", "Aster"):
            self.assertNotIn(secret, seen[0][2])
        self.store.set_value("use_lessons", True)
        self.assertIn("current version", memory.for_agent(self.store, "records_clerk"))
        self.assertEqual(memory.for_agent(self.store, "drafter"), "")

    def test_a_rule_with_names_or_numbers_is_replaced_by_a_plain_one(self):
        events = [{"type": "tool_result", "tool": "read_unit", "status": "error",
                   "output": {"error": "unit missing"}}]
        memory.learn(self.store, "q", {"outcome": "success"}, events,
                     lambda **_: "If Horizon paid 480000, check it.")
        self.assertNotIn("Horizon", str(memory.lessons(self.store)))

    def test_a_lesson_that_keeps_failing_is_retired(self):
        mistake = {"type": "evidence_dropped", "ids": []}
        memory.learn(self.store, "q", {"outcome": "success"}, [mistake])
        given = {"type": "lessons_given", "ids": ["evidence_dropped"]}
        self.assertIn("evidence_dropped", memory.pick_lessons(self.store))
        for _ in range(2):
            memory.learn(self.store, "q", {"outcome": "success"}, [given, mistake])
        self.assertEqual(memory.pick_lessons(self.store), {})

    def test_a_correction_drops_only_the_old_detail_from_earlier_answers(self):
        self.store.add_document(doc_id="answer_source", org="O1", matter="A",
                                text="Payment was on 28 March 2026. The amount is 480,000.")
        answer = ("Horizon says it paid on 28 March.\nThe certificate dispute concerns pressure "
                  "and whether it was voluntary.")
        memory.remember(self.store, LEAD, "A", "payment", {"answer": answer,
                        "outcome": "success", "evidence_ids": ["answer_source"]}, [])
        self.store.add_document(doc_id="answer_source", version="v2", org="O1", matter="A",
                                text="Payment was on 30 March 2026. The amount is 480,000.")
        wrong = memory.corrected_details(self.store, LEAD, ["answer_source:v1"])
        self.assertEqual(wrong, {"28 march"})
        with mock.patch.object(memory, "PASSAGE", 40):
            block, _ = memory.context(self.store, LEAD, "payment certificate pressure", "casefile")
        self.assertNotIn("paid on 28 March", block)
        self.assertIn("voluntary", block)

    def test_a_fact_with_a_year_its_source_does_not_show_is_refused(self):
        self.store.add_document(doc_id="notice", org="O1", matter="A",
                                text="The hearing is listed for 23 April 2026.")
        tools = Tools(self.store, LEAD, available=MATTER_TOOLS, matter="A", max_calls=10)
        self.assertIn("2023", tools.call("write_memory", {"key": "hearing", "value": "2023-04-23",
                                                          "source_id": "notice"})["error"])
        self.assertEqual(tools.call("write_memory", {"key": "hearing", "value": "2026-04-23",
                                                     "source_id": "notice"})["status"], "saved")

    def test_another_matter_can_neither_see_nor_touch_a_name(self):
        theirs = Actor("other", "O1", ("B",), can_execute=True)
        tools = Tools(self.store, theirs, available=MATTER_TOOLS, matter="B", max_calls=10)
        reply = tools.call("write_memory", {"key": "paid_on", "value": "7 April",
                                            "source_id": "session"})
        self.assertEqual(reply["status"], "saved")  # not told that matter A uses the name
        self.assertEqual(self.store.records("memory", theirs)["paid_on"]["value"], "7 April")
        self.assertEqual(self.store.records("memory", LEAD)["paid_on"]["value"], "28 March")
        self.assertEqual(self.store.records("memory")["O1/B/paid_on"]["value"], "7 April")
        self.assertTrue(memory.delete(self.store, LEAD, "paid_on"))
        self.assertEqual(self.store.records("memory", theirs)["paid_on"]["value"], "7 April")

    def test_an_older_database_is_upgraded_without_losing_records(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "old.db"
        old = sqlite3.connect(path)
        old.executescript("""
            CREATE TABLE records(area TEXT, record_id TEXT, org TEXT, matter TEXT,
              visibility TEXT, value TEXT, sources TEXT, updated_at TEXT,
              PRIMARY KEY(area, record_id));
            CREATE TABLE record_history(seq INTEGER PRIMARY KEY AUTOINCREMENT, area TEXT,
              record_id TEXT, old_value TEXT, old_sources TEXT, replaced_at TEXT);
            INSERT INTO records VALUES('memory','k','O1','A','team_internal','"new"','[]','t');
            INSERT INTO record_history VALUES(1,'memory','k','"old"','[]','t');""")
        old.close()
        for _ in range(2):  # opening again must not upgrade twice
            store = Store(path)
            self.assertEqual(store.records("memory")["k"]["value"], "new")
            row = store.db.execute("SELECT org, matter FROM record_history").fetchone()
            self.assertEqual(tuple(row), ("O1", "A"))
            store.put("memory", "k", "b", org="O1", matter="B")
            self.assertEqual(store.record_owner("memory", "k", "O1", "A")["value"], '"new"')
            store.close()

    def test_forgetting_a_date_catches_every_way_of_writing_it(self):
        for n, written in enumerate(("2026-03-30", "March 30, 2026", "30th Mar 2026")):
            self.fact(f"d{n}", written, ["session"])
        self.fact("other", "2026-03-31", ["session"])
        self.assertEqual(memory.forget(self.store, LEAD, "A", "30 March")["facts"], 3)
        self.assertIn("other", self.store.records("memory", LEAD))
        for again in ("2026-03-30", "Paid on 30 March.", "30th March 2026"):
            self.assertTrue(memory.is_forgotten(self.store, "A", again), again)
        self.assertFalse(memory.is_forgotten(self.store, "A", "31 March"))
        memory.allow_again(self.store, "A", "2026-03-30")
        self.assertFalse(memory.is_forgotten(self.store, "A", "30 March"))

    def test_hiding_a_corrected_detail_keeps_what_is_beside_it(self):
        text = "Paid Rs 4,80,000 on 28 March 2026 under TXN-1; 14,800,000 is another sum."
        shown = memory._mask(text, {"28 march", "480000"})
        self.assertNotIn("28 March", shown)
        self.assertNotIn("4,80,000", shown)
        self.assertIn("TXN-1", shown)
        self.assertIn("14,800,000", shown)

    def test_only_the_case_file_asks_a_lawyer_s_agent_to_save_facts(self):
        for strategy, person, asked in (("casefile", LEAD, True), ("recent", LEAD, False),
                                        ("casefile", CLIENT, False)):
            seen = []
            run_with_memory(self.store, person, "A", "payment?", strategy,
                            lambda goal: seen.append(goal) or {"outcome": "success", "answer": "a"},
                            None)
            self.assertEqual("write_memory" in seen[0], asked, (strategy, person.actor_id))

    def test_forgetting_removes_the_value_everywhere_and_it_cannot_come_back(self):
        self.fact("paid_on", "30 March", ["session"])
        memory.remember(self.store, LEAD, "A", "payment",
                        {"answer": "Paid on 30 March.\nThe amount is 480000."}, [])
        memory.summarise(self.store, self.store.get_value("history")[-1],
                         lambda system, text: "Paid on 30 March.\nAmount 480000.")
        self.assertEqual(memory.forget(self.store, CLIENT, "A", "30 March")["facts"], 0)
        self.assertEqual(memory.forget(self.store, LEAD, "A", "30 March")["facts"], 1)
        for strategy in memory.STRATEGIES:
            block, _ = memory.context(self.store, LEAD, "payment", strategy)
            self.assertNotIn("30 March", block, strategy)
        self.assertNotIn("28 March", str(self.store.records("memory")))  # history is gone too
        self.assertIn("amount", self.store.records("memory", LEAD))
        tools = Tools(self.store, LEAD, available=MATTER_TOOLS, max_calls=40, matter="A")
        again = tools.call("write_memory", {"key": "when", "value": "30 March",
                                            "source_id": "session"})
        self.assertIn("deleted", again["error"])

    def test_private_and_shared_work_are_summarised_apart(self):
        for visibility in ("team_internal", "lawyer_private"):
            item = {"org": "O1", "matter": "A", "visibility": visibility, "goal": "g",
                    "answer": visibility}
            memory.summarise(self.store, item, lambda system, text: f"about {item['visibility']}")
        block, _ = memory.context(self.store, CLIENT, "g", "summary")
        self.assertEqual(block, "")
        self.assertEqual(len(self.store.get_value("summaries")), 2)

    def test_the_loop_recalls_works_records_and_learns(self):
        client = mock.Mock()
        seen = []

        def work(goal):
            seen.append(goal)
            self.store.log("tool_call", tool="search_judgments", input={})
            self.store.log("evidence_dropped", ids=["x"])
            return {"outcome": "success", "answer": "A long enough answer about the payment."}

        for _ in range(2):
            turn = run_with_memory(self.store, LEAD, "A", "payment?", "casefile", work, client)
        self.assertIn("Lesson:", seen[1])
        self.assertEqual(turn["stats"]["upkeep_calls"], 0)
        self.assertEqual(memory.lessons(self.store)["evidence_dropped"]["hurt"], 1)


if __name__ == "__main__":
    unittest.main()
