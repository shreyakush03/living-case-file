"""Loads the Aster matter as it stands on 6 April, before any later event."""
from __future__ import annotations

import json
from pathlib import Path

from .library import read_jsonl
from .policy import Actor
from .store import Store

DOCUMENT_KIND = {"petition": "document", "response": "document", "meeting": "transcript"}


def load_actors(data_root: Path) -> dict[str, dict]:
    path = data_root / "story/characters.json"
    return {c["actor_id"]: c for c in json.loads(path.read_text(encoding="utf-8"))["characters"]}


def make_actor(person: dict) -> Actor:
    return Actor(
        actor_id=person["actor_id"], org=person["org"],
        allowed_matters=tuple(person["allowed_matters"]),
        allowed_visibility=tuple(person["allowed_visibility"]),
        can_approve=person["may_approve_story_sandbox_actions"],
        can_execute=person["may_execute_approved_story_actions"])


def load_initial(store: Store, data_root: Path) -> None:
    folder = data_root / "story"
    start = json.loads((folder / "initial_workspace.json").read_text(encoding="utf-8"))
    documents = {(d["document_id"], d["version"]): d for d in read_jsonl(folder / "documents.jsonl")}
    for item in start["documents"]:
        doc = documents[item["document_id"], item["version"]]
        kind = doc.get("kind") or DOCUMENT_KIND.get(doc["document_id"].split("-")[-1], "document")
        store.add_document(
            doc_id=doc["document_id"], version=doc["version"], text=doc["text"], org=doc["org"],
            matter=doc["matter"], visibility=doc["visibility"], kind=kind,
            supersedes=doc["supersedes"])
    areas = (("tasks", "tasks", "task_id"), ("calendar", "calendar", "event_id"),
             ("memory", "memory_records", "memory_id"), ("artifacts", "artifact_records", "artifact_id"))
    scope = ("org", "matter", "visibility", "source")
    for area, name, id_field in areas:
        for record in start[name]:
            value = {k: v for k, v in record.items() if k not in (*scope, id_field)}
            store.put(area, record[id_field], value, org=record["org"], matter=record["matter"],
                      visibility=record["visibility"], sources=[record.get("source", "initial")])
    store.log("story_loaded", clock=start["clock"])
