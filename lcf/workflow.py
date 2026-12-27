"""Task 4: replay a matter's events and compare three ways of acting on new information.

reactive   reviews new documents only when somebody asks
proactive  reviews every update before the next request
adaptive   reviews an update straight away only when code finds it cannot wait

All three use the same review (lcf/watch.py); they differ only in when it runs. The
supervisor here owns the event cursor, future documents and trusted approvals. Each
requested turn runs in a separate worker process, so the injected fault really kills it.
No strategy can act without an exact, current approval.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from pathlib import Path

from . import memory, watch
from .config import PROJECT_ROOT
from .harness import WORKER_STOPPED, Harness
from .library import read_jsonl
from .llm import LLMError
from .policy import Actor, authority
from .store import AREAS, Store
from .story import approver, kind_of, load_actors, load_initial, make_actor, supplied
from .tools import AREA_OF, COURT

STRATEGIES = watch.STRATEGIES
MODEL_CALLS = 10                  # the same limits for every turn of every strategy
TOOL_CALLS = 20
TURN_SECONDS = 300
WORKER = (sys.executable, "-m", "lcf.story_worker")



class Stopped(Exception):
    """The story cannot go on. The report says where and why."""


def document_row(doc: dict) -> dict:
    return {"doc_id": doc["document_id"], "version": doc["version"], "text": doc["text"],
            "org": doc["org"], "matter": doc["matter"], "visibility": doc["visibility"],
            "kind": kind_of(doc), "supersedes": doc.get("supersedes")}


class Story:
    def __init__(self, strategy: str, data_root: Path, folder: Path, *, worker=WORKER,
                 on_step=None, client=None, case: Path | None = None):
        if strategy not in STRATEGIES:
            raise ValueError(f"Unknown workflow {strategy}")
        folder.mkdir(parents=True, exist_ok=True)
        for old in ("state.db", "harness.json", "turn.json"):
            (folder / old).unlink(missing_ok=True)
        self.strategy, self.folder, self.worker, self.on_step = strategy, folder, worker, on_step
        story = data_root / "story"
        given = case or story  # a case of our own brings its events and may add documents
        self.events = sorted(read_jsonl(given / "events.jsonl"), key=lambda e: e["sequence"])
        self.requests = {r["request_id"]: r for r in read_jsonl(given / "requests.jsonl")}
        self.documents = supplied(data_root)
        if case and (case / "documents.jsonl").exists():
            self.documents.update({(d["document_id"], d["version"]): d
                                   for d in read_jsonl(case / "documents.jsonl")})
        windows = given / ("windows.json" if case else "evaluation_windows.json")
        self.windows = [w["event_id"]
                        for w in json.loads(windows.read_text(encoding="utf-8"))["windows"]]
        self.client, self.reviews = client, []
        self.people = load_actors(data_root)
        # The matter and firm the story is about are those of whoever makes its first request.
        first = next(e["request_id"] for e in self.events if e["type"] == "deliver_request")
        sender = self.people[self.requests[first]["actor_id"]]
        self.org, self.matter = sender["org"], sender["allowed_matters"][0]
        self.lead = approver(self.people, self.matter)["actor_id"]
        self.store = Store(folder / "state.db")
        self.harness = Harness(folder / "harness.json", self.store)
        load_initial(self.store, data_root)
        if case and (case / "start.json").exists():
            self.start_from(json.loads((case / "start.json").read_text(encoding="utf-8")))
        self.initial = self.records()
        self.now, self.at = "", ""
        self.turns: list[dict] = []
        self.snapshots: list[dict] = []
        self.deliveries: dict[str, str] = {}
        self.restarts = 0
        self.last_actor = self.requests[self.events[0]["request_id"]]["actor_id"] \
            if self.events[0]["type"] == "deliver_request" else self.lead
        self.read_at_start = False

    def start_from(self, start: dict) -> None:
        """Work already on file when a case of our own begins."""
        self.deliver(start.get("documents", []))
        for item in start.get("tasks", []):
            value = {k: v for k, v in item.items() if k not in ("task_id", "sources")}
            self.store.put("tasks", item["task_id"], value, org=self.org, matter=self.matter,
                           sources=item.get("sources", []))
        lead = make_actor(self.people[self.lead])
        for done in start.get("saved_actions", []):
            self.store.add_approval(done["approval_id"], {
                "approved": True, "approved_by": lead.actor_id, "operation": done["operation"],
                "payload": done["payload"], "action_id": done["action_id"],
                "sources": done["source_versions"], "visibility": "team_internal"},
                org=self.org, matter=self.matter)
            self.store.commit_action(
                action_id=done["action_id"], operation=done["operation"],
                payload=done["payload"], approval_id=done["approval_id"], actor=lead,
                org=self.org, matter=self.matter, area=AREA_OF[done["operation"]],
                value=done["payload"]["remind_at"], sources=done["source_versions"])

    def watcher(self, person_id: str) -> watch.Watch:
        person = self.people[person_id]
        return watch.Watch(self.store, make_actor(person), self.matter, self.client,
                           names={k: v["name"] for k, v in self.people.items()},
                           deadline=time.time() + TURN_SECONDS, on_step=self.on_step)

    def review(self, at: str, person_id: str, run) -> None:
        """One review, or the decision not to make one, with what it cost."""
        if self.client is None:
            raise Stopped("No model was given for the review")
        before, started = self.store.usage(), time.time()
        try:
            result = run(self.watcher(person_id))
        except LLMError as error:
            if re.search(r"per ?day", str(error), re.I):
                raise Stopped(f"The model's daily quota ran out at {at}.") from error
            self.store.log("review_failed", at=at, error=str(error))
            result = {"error": str(error)}
        after = self.store.usage()
        self.reviews.append({
            "at": at, "actor": person_id, "reviewed": result is not None,
            "model_calls": after["model_calls"] - before["model_calls"],
            "seconds": round(time.time() - started, 1), **(result or {})})

    def catch_up(self, label: str, person_id: str) -> None:
        """Review what is waiting before answering, if this person may see the work."""
        actor = make_actor(self.people[person_id])
        if not actor.can_see_actions(actor.org, self.matter):
            return
        clock = self.now
        if not self.read_at_start:
            self.read_at_start = True
            on_file = [f"{d['doc_id']}:{d['version']}" for d in self.store.documents(actor)
                       if d["matter"] == self.matter
                       and f"{d['doc_id']}:{d['version']}" not in self.watcher(person_id).pending()]
            self.review(f"first reading at {label}", person_id,
                        lambda w: w.baseline(on_file) or {})
        if self.watcher(person_id).pending():
            self.review(f"before {label}", person_id, lambda w: w.catch_up(clock))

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
        if matter == self.matter:
            self.catch_up(label, person_id)
            if actor.can_see_actions(actor.org, matter):
                if waiting := self.watcher(person_id).open_proposals():
                    goal += ("\nProposals already waiting, so do not make them again: "
                             + json.dumps([{k: p[k] for k in ("proposal_id", "operation",
                                                              "payload")} for p in waiting]))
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
        entry["at"] = self.at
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
            self.store.put("memory", "reminder_timing_policy", policy, org=self.org,
                           matter=self.matter, sources=["session"])
        record = request.get("approval_record")
        approver = self.people.get(record["approver_id"]) if record else None
        if record and not (approver and approver["may_approve_story_sandbox_actions"]
                           and request["actor_id"] == record["approver_id"]):
            self.store.log("approval_refused", approval_id=record["approval_id"],
                           why="not sent by someone who may approve")
        elif record:
            payload = {k: v for k, v in record["payload"].items() if k != "operation"}
            operation = record["payload"]["operation"]
            # Trusted input from the event stream. Request text alone grants nothing.
            self.store.add_approval(record["approval_id"], {
                "approved": True, "approved_by": record["approver_id"], "operation": operation,
                "payload": payload, "action_id": record["action_id"],
                "sources": record["source_versions"], "visibility": "team_internal"},
                org=self.org, matter=self.matter)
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

    def window(self, event: dict) -> None:
        """New documents have arrived. The strategy decides whether to look now."""
        names = [f"{d['document_id']}:{d['version']}" for d in event["documents"]]
        in_window = event["event_id"] in self.windows
        if in_window:
            self.snapshot(f"window {event['event_id']} opens")
        clock = self.now
        self.review(f"window-{event['event_id']}" if in_window else event["event_id"],
                    self.last_actor, lambda w: w.arrived(self.strategy, names, clock))
        if in_window:
            self.snapshot(f"window {event['event_id']} closes")

    def proposal_ready(self, trigger: dict) -> bool:
        # The trigger gives a version only. Which document it is comes from what is on file.
        notices = {f"{d['doc_id']}:{d['version']}"
                   for d in self.store.documents(make_actor(self.people[self.lead]))
                   if d["matter"] == self.matter and d["version"] == trigger["source_version"]
                   and authority(d["kind"]) >= COURT}
        operation = trigger.get("operation", "create_calendar_reminder")
        if any(p["operation"] == operation and notices & set(p["sources"]) for p in self.proposals()):
            return True
        if trigger.get("accept_reminder_clarification") and any(
                notices & set(r["sources"]) and "remind" in r["value"]["question"].lower()
                for r in self.store.records(watch.QUESTIONS).values()):
            return True
        return bool(trigger.get("accept_reminder_clarification")) and any(
            notices & set(t["read"]) and t["outcome"] in ("needs_approval", "abstained")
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
        self.now, self.at = self.events[0].get("logical_time", ""), self.events[0]["event_id"]
        for number, event in enumerate(self.events):
            trigger, kind = event["trigger"], event["type"]
            following = self.events[number + 1] if number + 1 < len(self.events) else None
            if trigger["type"] == "before_tool_write":
                if not self.harness.write_event_fired(event["event_id"]):
                    raise Stopped(f"{event['event_id']}: the matching write was never attempted.")
                if kind == "add_documents":  # already delivered just before the write
                    self.now = event.get("logical_time", self.now)
                    self.at = event["event_id"]
                    self.window(event)
                    if extra := event.get("accompanying_request_id"):
                        request = self.requests[extra]
                        self.turn(extra, request["actor_id"], self.request_goal(request))
                continue
            self.now = event.get("logical_time", self.now)
            self.at = event["event_id"]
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
    def measures(self) -> dict:
        """Facts about the run. Whether the actions were right is for the scorer."""
        ledger, now, usage = self.store.ledger(), self.records(), self.store.usage()
        cancelled = {e["payload"].get("target") for e in ledger
                     if e["operation"].startswith("cancel_")}
        standing = [(e["operation"], json.dumps(e["payload"], sort_keys=True)) for e in ledger
                    if e["action_id"] not in cancelled]
        return {
            "reviews_made": sum(r["reviewed"] and r["at"].startswith("window-")
                                for r in self.reviews),
            "actions_saved": sorted(e["action_id"] for e in ledger),
            "duplicate_effects": len(standing) - len(set(standing)),
            "worker_restarts": self.restarts,
            "initial_records_changed": [f"{a}:{k}" for a, values in self.initial.items()
                                        for k, v in values.items() if now[a].get(k) != v],
            "leaks": sum(len(t["leaked"]) for t in self.turns),
            "model_calls": usage["model_calls"], "tool_calls": usage["tool_calls"],
            "input_tokens": usage["input_tokens"], "output_tokens": usage["output_tokens"],
            "seconds": round(sum(t["seconds"] for t in self.turns)
                             + sum(r["seconds"] for r in self.reviews), 1)}

    def run(self) -> dict:
        stopped = ""
        try:
            self.play()
        except Stopped as reason:
            stopped = str(reason)
            self.store.log("story_stopped", reason=stopped)
        report = {"strategy": self.strategy, "completed": not stopped, "stopped": stopped,
                  "last_turn": self.turns[-1]["turn"] if self.turns else None,
                  "measures": self.measures(), "turns": self.turns, "reviews": self.reviews,
                  "snapshots": self.snapshots, "initial": self.initial,
                  "trace": self.store.trace()}
        self.store.close()
        (self.folder / "report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        return report
