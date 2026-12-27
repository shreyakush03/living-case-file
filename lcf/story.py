"""Loads the supplied matter, and answers who, what and when from its files.

Nothing here names a person, a document or a date: a different story in the same
format loads the same way.
"""
from __future__ import annotations

import json
from pathlib import Path

from .library import read_jsonl
from .policy import Actor
from .store import Store

# What a document is, when its record does not say: read from the folder it is filed in.
FOLDER_KIND = {"meetings": "transcript"}


def kind_of(doc: dict) -> str:
    folder = Path(doc.get("path") or "").parent.name
    return doc.get("kind") or FOLDER_KIND.get(folder, "document")


# --- people -------------------------------------------------------------------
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


def approver(people: dict, matter: str) -> dict:
    """The person who may approve actions on this matter."""
    return next(p for p in people.values()
                if matter in p["allowed_matters"] and p["may_approve_story_sandbox_actions"])


def second_reader_for(people: dict, matter: str, asker: str) -> dict:
    """Who challenges a finding: the matter's review lawyer if it has one, or else a
    colleague of the person who asked."""
    team = [p for p in people.values()
            if matter in p["allowed_matters"] and "team_internal" in p["allowed_visibility"]]
    return min(team, key=lambda p: ("review" not in p["role"].lower(), p["actor_id"] == asker),
               default=people[asker])


def researcher(people: dict, matter: str) -> dict | None:
    """The person who does research on this matter, if it has one."""
    return next((p for p in people.values() if matter in p["allowed_matters"]
                 and "research" in p["role"].lower()), None)


def client_of(people: dict, matter: str) -> str:
    """Who the firm acts for on this matter: the employer of the client's representative."""
    return next((p.get("employer", "") for p in people.values() if matter in p["allowed_matters"]
                 and "client representative" in p["role"].lower()), "")


# --- what arrives, and when -------------------------------------------------------
def opening_request(data_root: Path) -> dict:
    """The first request of the story. Its sender's matter is the one the story is about."""
    first = next(e for e in _events(data_root) if e["type"] == "deliver_request")
    return next(r for r in read_jsonl(data_root / "story/requests.jsonl")
                if r["request_id"] == first["request_id"])


def updates(data_root: Path) -> list[dict]:
    """Each delivery of new documents, in order: {"at": time, "documents": [(id, version)]}."""
    return [{"at": e["logical_time"],
             "documents": [(d["document_id"], d["version"]) for d in e["documents"]]}
            for e in _events(data_root) if e["type"] == "add_documents"]


def _events(data_root: Path) -> list[dict]:
    return sorted(read_jsonl(data_root / "story/events.jsonl"), key=lambda e: e["sequence"])


def supplied(data_root: Path) -> dict[tuple[str, str], dict]:
    return {(d["document_id"], d["version"]): d
            for d in read_jsonl(data_root / "story/documents.jsonl")}


def deliver(store: Store, data_root: Path, wanted: list) -> None:
    """Add supplied documents, given as (id, version), that are not on file yet."""
    documents = supplied(data_root)
    for key in wanted:
        if not store.document(*key):
            _add(store, documents[tuple(key)])


def _add(store: Store, doc: dict) -> None:
    store.add_document(
        doc_id=doc["document_id"], version=doc["version"], text=doc["text"], org=doc["org"],
        matter=doc["matter"], visibility=doc["visibility"], kind=kind_of(doc),
        supersedes=doc["supersedes"])


def load_initial(store: Store, data_root: Path) -> None:
    """The matter as it stands when the story opens, before any later event."""
    start = json.loads((data_root / "story/initial_workspace.json").read_text(encoding="utf-8"))
    documents = supplied(data_root)
    for item in start["documents"]:
        _add(store, documents[item["document_id"], item["version"]])
    areas = (("tasks", "tasks", "task_id"), ("calendar", "calendar", "event_id"),
             ("memory", "memory_records", "memory_id"), ("artifacts", "artifact_records", "artifact_id"))
    scope = ("org", "matter", "visibility", "source")
    for area, name, id_field in areas:
        for record in start[name]:
            value = {k: v for k, v in record.items() if k not in (*scope, id_field)}
            store.put(area, record[id_field], value, org=record["org"], matter=record["matter"],
                      visibility=record["visibility"], sources=[record.get("source", "initial")])
    store.log("story_loaded", clock=start["clock"])
