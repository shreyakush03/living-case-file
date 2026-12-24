"""Test-only controls: injected faults and information that has not arrived yet.

This lives in its own file, apart from the agent's store, so that a future
document can never reach the model's context before it is delivered.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from .store import Store

WORKER_STOPPED = 75


class Harness:
    def __init__(self, path: Path | str, store: Store):
        self.path = Path(path)
        self.store = store

    def _load(self) -> dict:
        return json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}

    def _save(self, **changes) -> None:
        state = {**self._load(), **changes}
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(state), encoding="utf-8")
        os.replace(temporary, self.path)

    # --- armed by the supervisor ---------------------------------------------
    def fail_tool(self, tool: str, error: str) -> None:
        self._save(failed_tools={**self._load().get("failed_tools", {}), tool: error})

    def arm_commit_timeout(self, stop_worker: bool) -> None:
        self._save(commit_timeout="armed", stop_worker=stop_worker)

    def commit_timeout_fired(self) -> bool:
        return self._load().get("commit_timeout") == "fired"

    def wait_for_task(self, task: str, event: dict, org: str, matter: str) -> None:
        self._save(milestone={"task": task, "event": event, "org": org, "matter": matter})

    def arm_before_write(self, event: dict) -> None:
        """Hold a story event until the first matching write is about to run."""
        self._save(before_write=event)

    def write_event_fired(self, event_id: str) -> bool:
        return event_id in self._load().get("fired", [])

    # --- called from the tool layer ------------------------------------------
    def before_write(self, operation: str, approval: dict) -> None:
        """Runs before the handler checks permissions and approval."""
        event = self._load().get("before_write")
        if not event or not operation.endswith("_calendar_reminder"):
            return
        if not any(s["version"] == event["version"] for s in approval.get("sources", [])):
            return
        self._save(before_write=None, fired=[*self._load().get("fired", []), event["event_id"]])
        for doc in event.get("documents", []):
            self.store.add_document(**doc)
            self.store.notify(f"A new version of {doc['doc_id']} has arrived: {doc['version']}.")
            self.store.log("document_added", document_id=doc["doc_id"], version=doc["version"])
        if event.get("fault"):
            self.arm_commit_timeout(stop_worker=True)

    def tool_error(self, tool: str) -> str | None:
        return self._load().get("failed_tools", {}).get(tool)

    def after_commit(self) -> bool:
        """Return True if the caller should see a timeout instead of success."""
        state = self._load()
        if state.get("commit_timeout") != "armed":
            return False
        self._save(commit_timeout="fired")
        self.store.log("fault", fault="commit_then_timeout_once", effect="saved before timeout")
        if state.get("stop_worker"):
            self.store.log("worker_stopped", reason="restart follows the timeout")
            self.store.close()
            os._exit(WORKER_STOPPED)
        return True

    def task_finished(self, name: str | None = None) -> bool:
        """Deliver the waiting event once its task is done.

        `name` is the deliverable just saved. None means the agent has declared
        all work complete, which also completes the awaited task.
        """
        milestone = self._load().get("milestone")
        if not milestone:
            return False
        if name is not None:
            wanted = set(re.findall(r"[a-z]+", milestone["task"].lower()))
            if not wanted <= set(re.findall(r"[a-z]+", name.lower())):
                return False
        self._save(milestone=None)
        self.store.log("milestone", task=milestone["task"])
        deliver_document(self.store, milestone["event"]["document"])
        return True


def deliver_document(store: Store, doc: dict) -> None:
    store.add_document(
        doc_id=doc["id"], version=doc.get("version", "v1"), text=doc["text"], org=doc["org"],
        matter=doc["matter"], kind=doc.get("kind", "document"),
        visibility=doc.get("visibility", "matter_shared"))
    store.log("document_added", document_id=doc["id"], matter=doc["matter"])
    actor = store.get_value("actor")
    if actor and doc["org"] == actor["org"] and doc["matter"] in actor["allowed_matters"]:
        store.notify(f"A new document has arrived: {doc['id']} (kind: {doc.get('kind')}).")
