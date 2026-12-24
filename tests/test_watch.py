"""The matter review with a scripted model. Every document here is invented."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lcf.llm import LLMError, Reply  # noqa: E402
from lcf.policy import Actor  # noqa: E402
from lcf.store import Store  # noqa: E402
from lcf.watch import ASSERTIONS, FLAGS, QUESTIONS, Watch  # noqa: E402

TODAY = "2030-05-01T09:00:00+00:00"


def claim(subject, value, quote, **more):
    return {"subject": subject, "value": value, "quote": quote, **more}


class Model:
    model = "scripted"

    def __init__(self, claims=None, decisions=()):
        self.claims, self.decisions, self.asked = claims or {}, list(decisions), []
        self.fail_on = None

    def generate(self, system, messages, tools, **_):
        name, prompt = tools[0]["name"], messages[0]["text"]
        self.asked.append(name)
        if name == self.fail_on:
            raise LLMError("The service is down")
        if name == "claims":
            found = next((v for k, v in self.claims.items() if f"--- {k} " in prompt), [])
            args = {"claims": found}
        else:
            args = {"decisions": self.decisions.pop(0) if self.decisions else []}
        return Reply("", [{"id": None, "name": name, "args": args}], None, 1, 1)


class Review(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store(Path(folder.name) / "s.db")
        self.addCleanup(self.store.close)
        self.lead = Actor("lead", "O", ("M",), can_approve=True, can_execute=True)

    def document(self, name, kind, text, version="v1", visibility="matter_shared"):
        self.store.add_document(doc_id=name, version=version, org="O", matter="M", kind=kind,
                                text=text, visibility=visibility)
        return f"{name}:{version}"

    def watch(self, model, actor=None):
        return Watch(self.store, actor or self.lead, "M", model)

    def reminder(self, date, source):
        return [{"type": "propose", "operation": "create_calendar_reminder", "reason": "listed",
                 "fields": {"hearing_at": date}, "source": source}]

    def test_a_new_listing_becomes_a_proposal_and_a_later_one_replaces_it(self):
        first = self.document("notice", "court_notice", "Hearing on 5 May 2030 in the morning.")
        model = Model({first: [claim("hearing_date", "2030-05-05", "Hearing on 5 May 2030 in")]},
                      [self.reminder("2030-05-05T10:00:00+00:00", first)])
        made = self.watch(model).review([first], TODAY)
        self.assertEqual([d["type"] for d in made["decisions"]], ["propose"])
        second = self.document("notice", "court_notice", "Hearing moved to 9 May 2030 now.", "v2")
        model.claims[second] = [claim("hearing_date", "2030-05-09", "Hearing moved to 9 May 2030")]
        model.decisions = [[{"type": "modify", "target": "1", "reason": "moved", "source": second,
                             "fields": {"hearing_at": "2030-05-09T10:00:00+00:00"}}]]
        made = self.watch(model).review([second], TODAY)
        self.assertEqual(made["changes"][0]["kind"], "changes")
        self.assertEqual([i["kind"] for i in made["affected"]], ["proposals"])
        self.assertEqual([p["status"] for p in self.store.proposals(self.lead)],
                         ["replaced", "needs_approval"])
        self.assertIn("proposals:1", self.store.records(FLAGS))

    def test_a_client_message_disputes_but_does_not_change_a_court_date(self):
        first = self.document("notice", "court_notice", "Hearing on 5 May 2030 in the morning.")
        note = self.document("note", "client_message", "I heard the hearing is on 3 May 2030.")
        model = Model({first: [claim("hearing_date", "2030-05-05", "Hearing on 5 May 2030 in")],
                       note: [claim("hearing_date", "2030-05-03", "the hearing is on 3 May 2030")]})
        made = self.watch(model).review([note, first], TODAY)
        self.assertEqual([c["kind"] for c in made["changes"]], ["new", "disputes"])
        held = self.store.records(ASSERTIONS)["hearing_date"]["value"]
        self.assertEqual(held["value"], "2030-05-05")

    def test_claims_the_document_does_not_show_are_refused(self):
        first = self.document("notice", "court_notice", "Hearing on 5 May 2030 in the morning.")
        model = Model({first: [claim("a", "2030-05-07", "Hearing on 5 May 2030 in"),
                               claim("b", "Room 9", "the hearing is in Room 9 today")]})
        self.assertEqual(self.watch(model).review([first], TODAY)["changes"], [])

    def test_the_reminder_time_follows_the_saved_rule_not_the_model(self):
        self.store.put("memory", "reminder_timing_policy", {
            "local_time": "09:30:00", "calendar_days_before_confirmed_hearing": 2},
            org="O", matter="M")
        first = self.document("notice", "court_notice", "Hearing on 5 May 2030 in the morning.")
        decision = self.reminder("2030-05-05T10:00:00+00:00", first)
        decision[0]["fields"]["remind_at"] = "2030-05-05T08:00:00+00:00"
        model = Model({first: [claim("hearing_date", "2030-05-05", "Hearing on 5 May 2030 in")]},
                      [decision])
        made = self.watch(model).review([first], TODAY)
        self.assertEqual(made["decisions"][0]["payload"]["remind_at"], "2030-05-03T09:30:00+00:00")

    def test_an_interrupted_review_carries_on_without_repeating_or_duplicating(self):
        first = self.document("notice", "court_notice", "Hearing on 5 May 2030 in the morning.")
        model = Model({first: [claim("hearing_date", "2030-05-05", "Hearing on 5 May 2030 in")]},
                      [self.reminder("2030-05-05T10:00:00+00:00", first)])
        model.fail_on = "decide"
        watch = self.watch(model)
        with self.assertRaises(LLMError):
            watch.arrived("proactive", [first], TODAY)
        self.assertEqual(watch.pending(), [first])
        model.fail_on = None
        watch.catch_up(TODAY)
        watch.review([first], TODAY)
        self.assertEqual(model.asked.count("claims"), 1)
        self.assertEqual(len(self.store.proposals(self.lead)), 1)

    def test_the_three_strategies_differ_only_in_when_they_review(self):
        note = self.document("note", "client_message", "Lunch was good.")
        for strategy, asked in (("reactive", 0), ("adaptive", 0), ("proactive", 1)):
            self.store.set_value("pending:M", [])
            self.store.set_value(f"read:M:{note}", None)
            model = Model()
            self.watch(model).arrived(strategy, [note], TODAY)
            self.assertEqual(len(model.asked), asked, strategy)
        notice = self.document("notice", "court_notice", "Hearing on 5 May 2030 in the morning.")
        self.assertIn("court", self.watch(Model()).gate([notice]))
        copy = self.document("again", "court_notice", "Hearing on 5 May 2030 in the morning.")
        self.assertEqual(self.watch(Model()).gate([copy]), "")

    def test_the_review_sees_only_what_the_person_may_read(self):
        secret = self.document("secret", "court_notice", "Private hearing on 5 May 2030 today.",
                               visibility="lawyer_private")
        client = Actor("client", "O", ("M",), ("matter_shared",))
        model = Model()
        self.watch(model, client).review([secret], TODAY)
        self.assertEqual(model.asked, [])

    def test_a_cancellation_that_names_only_the_entry_is_still_proposed(self):
        self.store.put("calendar", "r-1", "2030-05-04T10:00:00+00:00", org="O", matter="M")
        first = self.document("notice", "court_notice", "Hearing on 5 May 2030 is cancelled.")
        model = Model({first: [claim("hearing_date", "cancelled", "5 May 2030 is cancelled",
                                     cancels=True)]},
                      [[{"type": "cancel", "target": "r-1", "reason": "gone", "source": first}]])
        made = self.watch(model).review([first], TODAY)
        self.assertEqual([(d["type"], d["operation"]) for d in made["decisions"]],
                         [("cancel", "cancel_calendar_reminder")])

    def test_whoever_made_a_promise_may_move_it_even_if_the_model_does_not_say_who(self):
        meeting = self.document("meeting", "document",
                                "Sam: I will send the file by 3 May 2030.")
        message = self.document("message", "client_message",
                                "From: Sam.\nI will send the file on 7 May 2030 instead.")
        model = Model({meeting: [claim("file_due", "2030-05-03",
                                       "I will send the file by 3 May 2030")],
                       message: [claim("file_due", "2030-05-07",
                                       "I will send the file on 7 May 2030")]})
        watch = Watch(self.store, self.lead, "M", model, names={"sam": "Sam"})
        watch.baseline([meeting])
        self.assertEqual(watch.review([message], TODAY)["changes"][0]["kind"], "changes")

    def test_a_promise_in_a_numbered_transcript_belongs_to_its_speaker(self):
        talk = self.document("talk", "meeting", "Speakers: Sam, Kim.\n\n[M01] Kim: Who has it?\n\n"
                             "[M02] Sam: I'll send the file by 3 May 2030.")
        model = Model({talk: [claim("file_due", "2030-05-03", "I'll send the file by 3 May 2030")]})
        watch = Watch(self.store, self.lead, "M", model, names={"sam": "sam", "kim": "kim"})
        watch.baseline([talk])
        self.assertEqual(self.store.records(ASSERTIONS)["file_due"]["value"]["promised_by"], "Sam")

    def test_a_decision_without_a_source_rests_on_the_only_document_reviewed(self):
        first = self.document("notice", "court_notice", "Hearing on 5 May 2030 in the morning.")
        model = Model({first: [claim("hearing_date", "2030-05-05", "Hearing on 5 May 2030 in")]},
                      [self.reminder("2030-05-05T10:00:00+00:00", "")])
        made = self.watch(model).review([first], TODAY)
        self.assertEqual(made["decisions"][0]["sources"], [first])

    def test_a_question_is_asked_once(self):
        first = self.document("notice", "court_notice", "Hearing on 5 May 2030 in the morning.")
        ask = [{"type": "ask", "question": "When should the reminder be?", "reason": "unknown"}]
        model = Model({first: [claim("hearing_date", "2030-05-05", "Hearing on 5 May 2030 in")]},
                      [ask * 2])
        self.watch(model).review([first], TODAY)
        self.assertEqual(len(self.store.records(QUESTIONS)), 1)

    def test_a_changed_line_is_shown_to_the_model_and_logged_if_no_claim_covers_it(self):
        old = self.document("order", "court_notice", "Deposit Rs 40,000 by 2 June 2030.\n\n"
                            "Costs are reserved.")
        new = self.document("order", "court_notice", "Deposit Rs 40,000 by 21 June 2030.\n\n"
                            "Costs are reserved.", "v2")
        model = Model()
        prompts, answer = [], model.generate
        model.generate = lambda system, messages, tools, **more: (
            prompts.append(messages[0]["text"]), answer(system, messages, tools, **more))[1]
        watch = self.watch(model)
        watch.read(self.store.document(*new.split(":")))
        self.assertIn("was: Deposit Rs 40,000 by 2 June 2030.", prompts[0])
        self.assertIn("now: Deposit Rs 40,000 by 21 June 2030.", prompts[0])
        unread = [e for e in self.store.trace() if e["type"] == "changed_line_unread"]
        self.assertEqual([e["line"] for e in unread], ["Deposit Rs 40,000 by 21 June 2030."])

    def test_a_date_from_another_sentence_is_not_the_hearing_date(self):
        memo = self.document("memo", "court_notice", "Issued: 3 June 2030\n"
                             "Parties: the bench sits at 14:15 for this hearing.")
        model = Model({memo: [claim("hearing_time", "2030-06-03T14:15", "bench sits at 14:15")]},
                      [self.reminder("2030-06-03T14:15:00+00:00", memo)])
        made = self.watch(model).review([memo], TODAY)
        self.assertEqual((made["changes"], made["decisions"]), ([], []))

    def test_a_cancellation_that_gives_another_date_is_a_change(self):
        first = self.document("list", "court_notice", "The appeal is listed for 6 June 2030.")
        second = self.document("list", "court_notice", "The listing of 6 June 2030 is withdrawn "
                               "and the appeal is listed for 18 June 2030.", "v2")
        model = Model({first: [claim("hearing_date", "2030-06-06", "listed for 6 June 2030")],
                       second: [claim("hearing_date", "2030-06-18", "listed for 18 June 2030",
                                      cancels=True)]})
        watch = self.watch(model)
        watch.baseline([first])
        change = watch.review([second], TODAY)["changes"][0]
        self.assertEqual((change["kind"], change["after"]["status"]), ("changes", "current"))

    def test_a_second_proposal_for_the_same_hearing_changes_the_first(self):
        first = self.document("list", "court_notice", "The appeal is listed for 6 June 2030.")
        note = self.document("clerk", "court_notice", "Courtroom 4 will hear it on 6 June 2030.")
        again = self.reminder("2030-06-06T10:00:00+00:00", note)
        again[0]["fields"]["location"] = "Courtroom 4"
        model = Model(decisions=[self.reminder("2030-06-06T10:00:00+00:00", first), again])
        model.claims = {first: [claim("hearing_date", "2030-06-06", "listed for 6 June 2030")],
                        note: [claim("courtroom", "4", "Courtroom 4 will hear it")]}
        self.watch(model).review([first], TODAY)
        made = self.watch(model).review([note], TODAY)
        self.assertEqual([d["type"] for d in made["decisions"]], ["modify"])
        self.assertEqual([p["status"] for p in self.store.proposals(self.lead)],
                         ["replaced", "needs_approval"])


if __name__ == "__main__":
    unittest.main()
