"""Approvals that outlive their facts, and effects saved twice. All data is invented."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lcf.policy import Actor  # noqa: E402
from lcf.store import Store  # noqa: E402
from lcf.tools import Tools  # noqa: E402

REMINDER = {"date": "2030-05-04"}


class Approvals(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store(Path(folder.name) / "s.db")
        self.addCleanup(self.store.close)
        lead = Actor("lead", "O", ("M",), can_approve=True, can_execute=True)
        self.tools = Tools(self.store, lead, available=("apply_action",), max_calls=99, matter="M")
        self.document("notice", "court_notice", "Invented. Hearing on 5 May 2030.")

    def document(self, name, kind, text):
        self.store.add_document(doc_id=name, org="O", matter="M", kind=kind, text=text)

    def approve(self, approval, operation="create_calendar_reminder", payload=REMINDER,
                source="notice"):
        self.store.add_approval(approval, {
            "approved": True, "operation": operation, "payload": payload, "action_id": approval,
            "sources": [{"document_id": source, "version": "v1"}]}, org="O", matter="M")

    def apply(self, approval, operation="create_calendar_reminder", payload=REMINDER):
        return self.tools.call("apply_action", {"approval_id": approval, "operation": operation,
                                                "payload": payload})

    def test_two_approvals_for_the_same_reminder_save_it_once(self):
        self.approve("A1")
        self.approve("A2")
        self.assertEqual(self.apply("A1")["status"], "done")
        self.assertEqual(self.apply("A2"), {**self.apply("A2"), "status": "already_done",
                                            "action_id": "A1"})
        self.assertEqual(len(self.store.ledger()), 1)

    def test_a_new_court_order_stops_an_earlier_approval(self):
        self.approve("A1")
        self.document("order", "court_order", "Invented. The 5 May 2030 hearing is vacated.")
        self.assertIn("order:v1 arrived after", self.apply("A1")["reason"])
        self.assertEqual(self.store.ledger(), [])
        self.approve("A1")  # recording the same approval again does not refresh it
        self.assertEqual(self.apply("A1")["status"], "blocked")

    def test_a_person_may_approve_again_after_reading_it(self):
        self.approve("A1")
        self.document("order", "court_order", "Invented. An order about costs only.")
        self.approve("A2")
        self.assertEqual(self.apply("A2")["status"], "done")

    def test_a_repeated_notice_or_a_client_message_stops_nothing(self):
        self.approve("A1")
        self.document("copy", "court_notice", "Invented. Hearing on 5 May 2030.")
        self.document("chat", "client_message", "Invented. Is it on the 6th?")
        self.assertEqual(self.apply("A1")["status"], "done")

    def test_work_not_resting_on_a_court_document_is_not_stopped(self):
        self.document("minutes", "transcript", "Invented. Sam sends the file by 2 May.")
        task = {"owner": "sam", "due": "2030-05-02"}
        self.approve("T1", "create_task", task, source="minutes")
        self.document("order", "court_order", "Invented. An order.")
        self.assertEqual(self.apply("T1", "create_task", task)["status"], "done")

    def test_cancelling_needs_its_own_approval_and_keeps_the_history(self):
        self.approve("A1")
        self.apply("A1")
        cancel = {"target": "A1"}
        self.assertEqual(self.apply("A1", "cancel_calendar_reminder", cancel)["status"], "blocked")
        self.approve("C1", "cancel_calendar_reminder", cancel)
        self.assertEqual(self.apply("C1", "cancel_calendar_reminder", cancel)["status"], "done")
        saved = self.store.records("calendar")["A1"]["value"]
        self.assertEqual(saved, {"status": "cancelled", "was": "2030-05-04"})
        self.approve("A3")  # once cancelled, the same reminder may be made again
        self.assertEqual(self.apply("A3")["status"], "done")

    def test_a_change_to_something_that_does_not_exist_is_blocked(self):
        self.approve("C1", "cancel_calendar_reminder", {"target": "nothing"})
        outcome = self.apply("C1", "cancel_calendar_reminder", {"target": "nothing"})
        self.assertEqual(outcome["status"], "blocked")
        self.assertEqual(self.store.ledger(), [])


if __name__ == "__main__":
    unittest.main()
