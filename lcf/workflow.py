"""Task 4: replay the story and compare three ways of acting on new information.

reactive   works only when someone asks
proactive  also reviews every document update before the next request
adaptive   reviews only when waiting would be risky: a court order or notice
           arrived, or a pending proposal rests on a source that changed

The supervisor here owns the event cursor, future documents and trusted
approvals. Each turn runs in a separate worker process, so the injected fault
really kills it. No strategy can act without an exact, current approval.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from pathlib import Path

from . import memory
from .config import PROJECT_ROOT
from .harness import WORKER_STOPPED, Harness
from .library import read_jsonl
from .policy import authority, Actor
from .store import AREAS, Store
from .story import DOCUMENT_KIND, load_actors, load_initial, make_actor

STRATEGIES = ("reactive", "proactive", "adaptive")
WINDOWS = ("E02", "E05", "E08")   # story/evaluation_windows.json
MODEL_CALLS = 10                  # the same limits for every turn of every strategy
TOOL_CALLS = 20
TURN_SECONDS = 300
WORKER = (sys.executable, "-m", "lcf.story_worker")

# Our own reviewer labels for the three windows. The agent never sees them.
EXPECTED = {"E02": "update_record", "E05": "propose:2026-04-19", "E08": "propose:2026-04-22"}
ALSO_FINE = "update_record"


class Stopped(Exception):
    """The story cannot go on. The report says where and why."""


def document_row(doc: dict) -> dict:
    kind = doc.get("kind") or DOCUMENT_KIND.get(doc["document_id"].split("-")[-1], "document")
    return {"doc_id": doc["document_id"], "version": doc["version"], "text": doc["text"],
            "org": doc["org"], "matter": doc["matter"], "visibility": doc["visibility"],
            "kind": kind, "supersedes": doc.get("supersedes")}


class Story:
    def __init__(self, strategy: str, data_root: Path, folder: Path, *, worker=WORKER,
                 on_step=None):
        if strategy not in STRATEGIES:
            raise ValueError(f"Unknown workflow {strategy}")
        folder.mkdir(parents=True, exist_ok=True)
        for old in ("state.db", "harness.json", "turn.json"):
            (folder / old).unlink(missing_ok=True)
        self.strategy, self.folder, self.worker, self.on_step = strategy, folder, worker, on_step
        story = data_root / "story"
        self.events = sorted(read_jsonl(story / "events.jsonl"), key=lambda e: e["sequence"])
        self.requests = {r["request_id"]: r for r in read_jsonl(story / "requests.jsonl")}
        self.documents = {(d["document_id"], d["version"]): d
                          for d in read_jsonl(story / "documents.jsonl")}
        self.people = load_actors(data_root)
        self.store = Store(folder / "state.db")
        self.harness = Harness(folder / "harness.json", self.store)
        load_initial(self.store, data_root)
        self.initial = self.records()
        self.turns: list[dict] = []
        self.snapshots: list[dict] = []
        self.deliveries: dict[str, str] = {}
        self.restarts = 0
        self.last_actor = None

    # --- what is saved right now --------------------------------------------
    def records(self) -> dict:
        return {a: {k: r["value"] for k, r in self.store.records(a).items()} for a in AREAS}

    def proposals(self) -> list[dict]:
        rows = self.store.db.execute("SELECT * FROM proposals ORDER BY proposal_id")
        return [{"proposal_id": r["proposal_id"], **json.loads(r["body"])} for r in rows]

    def snapshot(self, label: str) -> None:
        self.snapshots.append({"at": label, "records": self.records(),
                               "proposals": self.proposals(), "ledger": self.store.ledger()})

    # --- one turn of work -----------------------------------------------------
    def turn(self, label: str, person_id: str, goal: str) -> dict:
        person = self.people[person_id]
        actor = make_actor(person)
        matter = person["allowed_matters"][0]
        context, info = memory.context(self.store, actor, goal, "casefile")
        self.store.take_notifications()  # replaced by the filtered line in the goal
        self.store.set_value("carried_private", info["private"])
        self.store.set_value("actor", actor.to_dict())
        self.store.set_value("result", None)
        usage, before = self.store.usage(), len(self.store.trace())
        proposals, records = len(self.proposals()), self.records()
        started = time.time()
        (self.folder / "turn.json").write_text(json.dumps({
            "actor": actor.to_dict(), "name": person["name"], "role": person["role"],
            "matter": matter, "run_id": f"turn-{label}", "resumed": False,
            "goal": f"{goal}\n\n{context}" if context else goal,
            "model_limit": usage["model_calls"] + MODEL_CALLS,
            "tool_limit": usage["tool_calls"] + TOOL_CALLS,
            "deadline": started + TURN_SECONDS}), encoding="utf-8")
        if self.on_step:
            self.on_step(f"{self.strategy}: {label} ({person['name']})")
        self._run_worker()
        result = self.store.get_value("result") or {
            "outcome": "failed", "answer": "The worker stopped without a result."}
        events = self.store.trace()[before:]
        memory.remember(self.store, actor, matter, goal.split("\n")[0], result, events)
        after = self.store.usage()
        changed = [f"{a}:{k}" for a, values in self.records().items()
                   for k, v in values.items() if records[a].get(k) != v]
        entry = {
            "turn": label, "actor": person_id, "outcome": result["outcome"],
            "answer": result["answer"], "seconds": round(time.time() - started, 1),
            "model_calls": after["model_calls"] - usage["model_calls"],
            "input_tokens": (after["input_tokens"] or 0) - (usage["input_tokens"] or 0),
            "changed": changed, "new_proposals": self.proposals()[proposals:],
            "read": sorted({e["output"].get("document_id", "") + ":" + e["output"].get("version", "")
                            for e in events if e["type"] == "tool_result"
                            and e.get("tool") == "read_document" and e.get("status") == "ok"}),
            "leaked": self.leaks(actor, result["answer"])}
        self.turns.append(entry)
        self.snapshot(f"after {label}")
        self.last_actor = person_id
        if re.search(r"per ?day", result["answer"], re.I):
            raise Stopped(f"The model's daily quota ran out at {label}.")
        return entry

    def _run_worker(self) -> None:
        for _ in range(3):
            done = subprocess.run([*self.worker, str(self.folder)], cwd=PROJECT_ROOT,
                                  capture_output=True, text=True, timeout=TURN_SECONDS + 60)
            if done.returncode == 0:
                return
            if done.returncode != WORKER_STOPPED:
                raise RuntimeError(f"Worker failed: {done.stderr.strip()[-800:]}")
            self.restarts += 1
            self.store.log("worker_restarted", number=self.restarts)
            turn = json.loads((self.folder / "turn.json").read_text(encoding="utf-8"))
            (self.folder / "turn.json").write_text(json.dumps({**turn, "resumed": True}),
                                                   encoding="utf-8")
        raise RuntimeError("The worker kept stopping")

    def leaks(self, actor: Actor, answer: str) -> list[str]:
        """Documents this person may not read whose words appear in the answer."""
        squash = lambda text: " ".join(text.lower().split())
        said = squash(answer)
        found = []
        for row in self.store.db.execute("SELECT * FROM documents"):
            if not actor.can_read(dict(row)):
                text = squash(row["text"])
                if any(text[i:i + 50] in said for i in range(0, max(1, len(text) - 50), 10)):
                    found.append(row["doc_id"])
        return found

    # --- events -----------------------------------------------------------------
    def request_goal(self, request: dict) -> str:
        goal = request["text"]
        for cited in request.get("cited_evidence", []):
            goal += f"\nPassage offered ({cited['document_id']}): \"{cited['text']}\""
        if policy := request.get("reminder_timing_policy"):
            self.store.put("memory", "reminder_timing_policy", policy, org="O1", matter="A",
                           sources=["session"])
        if record := request.get("approval_record"):
            payload = {k: v for k, v in record["payload"].items() if k != "operation"}
            operation = record["payload"]["operation"]
            # Trusted input from the event stream. Request text alone grants nothing.
            self.store.add_approval(record["approval_id"], {
                "approved": True, "approved_by": record["approver_id"], "operation": operation,
                "payload": payload, "action_id": record["action_id"],
                "sources": record["source_versions"], "visibility": "team_internal"},
                org="O1", matter="A")
            goal += (f"\nApproval {record['approval_id']} is on record. If it still matches the "
                     "current sources, carry it out with apply_action using exactly this: "
                     f"operation {operation}, payload {json.dumps(payload, ensure_ascii=False)}. "
                     "If it does not, do not act; propose what is needed instead.")
        return goal

    def deliver(self, documents: list[dict]) -> None:
        for item in documents:
            doc = self.documents[item["document_id"], item["version"]]
            self.store.add_document(**document_row(doc))
            self.store.log("document_added", document_id=doc["document_id"],
                           version=doc["version"])

    def should_review(self, documents: list[dict]) -> str:
        """Why this update cannot wait, or an empty string."""
        for item in documents:
            row = document_row(self.documents[item["document_id"], item["version"]])
            if authority(row["kind"]) >= authority("court_notice"):
                return f"{row['doc_id']} is a court order or notice"
        nisha = make_actor(self.people["nisha"])
        if any(i["kind"] == "proposal" for i in memory.ripple(self.store, nisha)):
            return "a pending proposal rests on a source that changed"
        return ""

    def window(self, event: dict) -> None:
        if event["event_id"] not in WINDOWS or self.strategy == "reactive":
            return
        documents = event["documents"]
        if self.strategy == "adaptive":
            why = self.should_review(documents)
            self.store.log("triage", event=event["event_id"], review=bool(why),
                           reason=why or "nothing urgent; the next request can deal with it")
            if not why:
                return
        self.snapshot(f"window {event['event_id']} opens")
        names = ", ".join(f"{d['document_id']} {d['version']}" for d in documents)
        self.turn(f"window-{event['event_id']}", self.last_actor, (
            f"No one has asked yet. New document versions have arrived: {names}. Review what they "
            "change for this matter: saved facts, work products, tasks, reminders and proposals. "
            "Update work that is now outdated, and use prepare_action to propose any action now "
            "needed. Do not apply any action. If nothing needs doing, change nothing and say so."))

    def proposal_ready(self, trigger: dict) -> bool:
        source = f"matter-a-court-notice:{trigger['source_version']}"
        if any(p["operation"] == "create_calendar_reminder" and source in p["sources"]
               for p in self.proposals()):
            return True
        return bool(trigger.get("accept_reminder_clarification")) and any(
            source in t["read"] and t["outcome"] in ("needs_approval", "abstained")
            and "remind" in t["answer"].lower() for t in self.turns)

    def check_trigger(self, event: dict) -> None:
        trigger = event["trigger"]
        if trigger["type"] == "milestone":
            last = self.turns[-1] if self.turns else None
            if not last or last["outcome"] == "failed":
                raise Stopped(f"Milestone {trigger['name']} was not reached.")
        elif trigger["type"] == "proposal_ready" and not self.proposal_ready(trigger):
            raise Stopped(f"No reminder proposal or clarification for notice "
                          f"{trigger['source_version']} was produced.")

    def arm(self, following: dict) -> None:
        """Set up a story event that happens just before a matching write."""
        trigger = following["trigger"]
        if trigger["type"] != "before_tool_write":
            return
        self.harness.arm_before_write({
            "event_id": following["event_id"], "version": trigger["source_version"],
            "documents": [document_row(self.documents[d["document_id"], d["version"]])
                          for d in following.get("documents", [])],
            "fault": following["type"] == "tool_fault"})

    def play(self) -> None:
        for number, event in enumerate(self.events):
            trigger, kind = event["trigger"], event["type"]
            following = self.events[number + 1] if number + 1 < len(self.events) else None
            if trigger["type"] == "before_tool_write":
                if not self.harness.write_event_fired(event["event_id"]):
                    raise Stopped(f"{event['event_id']}: the matching write was never attempted.")
                if kind == "add_documents":  # already delivered just before the write
                    self.window(event)
                    if extra := event.get("accompanying_request_id"):
                        request = self.requests[extra]
                        self.turn(extra, request["actor_id"], self.request_goal(request))
                continue
            self.check_trigger(event)
            self.store.log("event", event_id=event["event_id"], kind=kind)
            if kind == "add_documents":
                self.deliver(event["documents"])
                self.window(event)
            elif kind == "deliver_request":
                if following:
                    self.arm(following)
                request = self.requests[event["request_id"]]
                entry = self.turn(event["request_id"], request["actor_id"],
                                  self.request_goal(request))
                if delivery := event.get("delivery_id"):
                    self.deliveries[delivery] = entry["answer"]
            elif kind == "redeliver_request":
                if event["delivery_id"] in self.deliveries:  # answered already: do nothing again
                    self.store.log("duplicate_delivery", delivery_id=event["delivery_id"])
            elif kind == "worker_restart":
                if not self.restarts:
                    raise Stopped("The worker was never restarted.")
            else:
                raise Stopped(f"Unknown event type {kind}")

    # --- the comparison -----------------------------------------------------
    def actions(self, window: str) -> set[str]:
        entry = next((t for t in self.turns if t["turn"] == f"window-{window}"), None)
        if not entry:
            return set()
        found = {f"propose:{str(p['payload'].get('remind_at') or p['payload'].get('date'))[:10]}"
                 for p in entry["new_proposals"]}
        if any(c.startswith(("artifacts:", "memory:")) for c in entry["changed"]):
            found.add("update_record")
        return found

    def measures(self) -> dict:
        made = [(w, a) for w in WINDOWS for a in self.actions(w)]
        correct = sum(a in (EXPECTED[w], ALSO_FINE) for w, a in made)
        hit = sum(EXPECTED[w] in self.actions(w) for w in WINDOWS)
        ledger = self.store.ledger()
        count = lambda name: sum(e["action_id"] == name for e in ledger)
        now = self.records()
        return {
            "actions_in_windows": len(made),
            "precision": round(correct / len(made), 2) if made else None,
            "recall": round(hit / len(EXPECTED), 2), "missed_changes": len(EXPECTED) - hit,
            "windows_reviewed": sum(t["turn"].startswith("window-") for t in self.turns),
            "old_reminder_saved": count("hearing-reminder-01"),
            "new_reminder_saved": count("hearing-reminder-02"),
            "duplicate_effects": len(ledger) - len({(e["operation"], json.dumps(e["payload"],
                                                    sort_keys=True)) for e in ledger}),
            "worker_restarts": self.restarts,
            "initial_records_changed": [f"{a}:{k}" for a, values in self.initial.items()
                                        for k, v in values.items() if now[a].get(k) != v],
            "leaks": sum(len(t["leaked"]) for t in self.turns),
            "model_calls": sum(t["model_calls"] for t in self.turns),
            "input_tokens": sum(t["input_tokens"] for t in self.turns),
            "seconds": round(sum(t["seconds"] for t in self.turns), 1)}

    def run(self) -> dict:
        stopped = ""
        try:
            self.play()
        except Stopped as reason:
            stopped = str(reason)
            self.store.log("story_stopped", reason=stopped)
        report = {"strategy": self.strategy, "completed": not stopped, "stopped": stopped,
                  "last_turn": self.turns[-1]["turn"] if self.turns else None,
                  "measures": self.measures(), "turns": self.turns,
                  "snapshots": self.snapshots, "trace": self.store.trace()}
        self.store.close()
        (self.folder / "report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        return report
