"""Set up one investigation in its own folder and run it, for the command line and the API."""
from __future__ import annotations

import json
import shutil
from dataclasses import replace
from pathlib import Path

from ..config import DATA_ROOT
from ..library import Library, read_jsonl
from ..llm import LLMError
from ..policy import Actor
from ..store import AREAS, Store
from ..story import DOCUMENT_KIND, load_actors, load_initial, make_actor
from .evidence import Retriever
from .graphs import deadline, run
from .nodes import MATTER_HEADING, Deps
from .state import isolated_store, new_state, step
from .verifier import verify_claim

CHALLENGER = "kavya"
CURRENT = [("matter-a-response", "v2"), ("matter-a-meeting", "v2")]  # arrived after the opening


def deliver(store: Store, wanted: list) -> None:
    documents = {(d["document_id"], d["version"]): d
                 for d in read_jsonl(DATA_ROOT / "story/documents.jsonl")}
    for key in wanted:
        if store.document(*key):
            continue
        doc = documents[key]
        kind = doc.get("kind") or DOCUMENT_KIND.get(doc["document_id"].split("-")[-1], "document")
        store.add_document(doc_id=doc["document_id"], version=doc["version"], text=doc["text"],
                           org=doc["org"], matter=doc["matter"], visibility=doc["visibility"],
                           kind=kind, supersedes=doc["supersedes"])


def second_reader(challenger: Actor, requester: Actor) -> Actor:
    """The challenger never reads more than the person who asked may read.

    Otherwise what only the firm may see could reach a client through her findings.
    """
    return replace(
        challenger,
        allowed_matters=tuple(m for m in challenger.allowed_matters
                              if m in requester.allowed_matters),
        allowed_visibility=tuple(v for v in challenger.allowed_visibility
                                 if v in requester.allowed_visibility))


def current_documents(item: dict, store: Store, actor: Actor) -> list[dict]:
    """The newest version of each document of the matter that this person may read."""
    return list({d["doc_id"]: d for d in store.documents(actor)
                 if d["matter"] == item.get("matter_id", d["matter"])}.values())


def add_team(store: Store, people: dict, matter: str, org: str) -> None:
    """Who works on the matter, from the firm's own list, as a document that can be cited."""
    lines = [f"{p['name']}: {p['role']}, {p['employer']}." for p in people.values()
             if p["org"] == org and matter in p["allowed_matters"]]
    store.add_document(doc_id=f"matter-{matter.lower()}-team", version="v1", org=org,
                       matter=matter, visibility="team_internal", kind="document",
                       text=f"PEOPLE ON MATTER {matter}\n" + "\n".join(lines))


def add_workspace(store: Store, records_from: Store, actor: Actor, matter: str) -> None:
    """Tasks, dates, drafts and saved findings, as a document that can be cited.

    Only what this person may read, and nothing marked lawyer private, so a question
    about progress has something to stand on.
    """
    lines, levels = [], set()
    for area in (*AREAS, "findings"):  # "findings" is living.AREA
        for name, record in records_from.records(area, actor).items():
            if record["matter"] != matter or record["visibility"] == "lawyer_private":
                continue
            value = record["value"]
            if isinstance(value, dict):
                value = "; ".join(f"{k}: {v}" for k, v in value.items()
                                  if k in ("title", "owner", "due", "at", "status", "claim",
                                           "state", "text", "value") and v)
            lines.append(f"{area} {name.split('/')[-1]}: {value}")
            levels.add(record["visibility"])
    if lines:
        store.add_document(
            doc_id=f"matter-{matter.lower()}-workspace", version="v1", org=actor.org,
            matter=matter, kind="document",
            visibility="team_internal" if "team_internal" in levels else "matter_shared",
            text=f"WORK RECORDED ON MATTER {matter}\n" + "\n".join(lines))


def question_text(item: dict, store: Store, actor: Actor) -> str:
    names = item.get("context_versions")
    if names is None:  # a new question: whatever is current and readable
        documents = current_documents(item, store, actor)
    else:
        documents = [store.document(*name.split(":")) for name in names]
    lines = [item["question"] + MATTER_HEADING]
    for doc in documents:
        if doc and actor.can_read(doc):
            lines.append(f"--- {doc['doc_id']}:{doc['version']} ---\n{doc['text']}")
    if offered := item.get("offered_passage"):
        lines.append(f"\nSomeone offers {offered['document_id']} at {offered['start']} as "
                     "support. Test it.")
    return "\n".join(lines)


def given_passages(item: dict, retriever: Retriever) -> dict:
    """The starting leads the question supplies, the same for every strategy."""
    found = {}
    for document_id in item.get("seed_document_ids") or []:
        hit = next((h for h in retriever.search(item["question"], limit=10)
                    if h["document_id"] == document_id), None)
        hit = hit or retriever.judgment(document_id)
        found[hit["evidence_id"]] = {**hit, "found_by": "seed"}
    if offered := item.get("offered_passage"):
        hit = retriever.judgment(offered["document_id"], offered["start"], offered["end"],
                                 found_by="offered")
        found[hit["evidence_id"]] = hit
    if item.get("context_versions") is None:  # a new question may be about the matter itself
        for doc in current_documents(item, retriever.store, retriever.actor):
            hit = retriever.document(doc["doc_id"], doc["version"], found_by="context")
            found[hit["evidence_id"]] = hit
    return found


def run_one(strategy: str, item: dict, profile: str, library: Library, client, *,
            folder: Path, budget=None, resume=False, answer=None, human_review=False,
            on_step=None, matter_file: Path | None = None, knowledge: str = "",
            records_file: Path | None = None) -> dict:
    """matter_file is a lasting matter to start from. The run works on a copy of it."""
    people = load_actors(DATA_ROOT)
    actor = make_actor(people[item["actor_id"]])
    matter = item.get("matter_id") or people[item["actor_id"]]["allowed_matters"][0]
    if resume or answer is not None:
        store = Store(folder / "state.db")
    else:
        shutil.rmtree(folder, ignore_errors=True)
        store = isolated_store(folder, matter_file)
        if not matter_file:
            load_initial(store, DATA_ROOT)
            deliver(store, CURRENT)
        if item.get("context_versions") is None:
            add_team(store, people, matter, actor.org)
            lasting = records_file and Path(records_file).exists()
            records = Store(records_file) if lasting else store
            add_workspace(store, records, actor, matter)
            if lasting:
                records.close()
    try:
        retriever = Retriever(library, store, actor, profile)
        state = new_state(question_text(item, store, actor), actor=actor, matter=matter,
                          strategy=strategy, profile=profile, budget=budget,
                          investigation_id=folder.name, matter_knowledge=knowledge)
        state["own"] = item.get("context_versions") is None
        state["evidence"] = given_passages(item, retriever)
        challenger = second_reader(make_actor(people[CHALLENGER]), actor)
        deps = Deps(store, retriever, client, deadline(),
                    challenger=Retriever(library, store, challenger, profile),
                    human_review=human_review, on_step=on_step)
        result = run(strategy, state, deps, folder, answer=answer)
        result["usage"] = store.usage()
        (folder / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        return result
    finally:
        store.close()


VERDICTS = {"supported": "verified", "contradicted": "rejected", "unsupported": "rejected",
            "unresolved": "unresolved"}


def check_one(citation: dict, actor_id: str, library: Library, client, *, folder: Path,
              matter_file: Path, on_step=None) -> dict:
    """Check one flagged citation against its source, with the check every strategy uses."""
    shutil.rmtree(folder, ignore_errors=True)
    store = isolated_store(folder, matter_file)
    try:
        actor = make_actor(load_actors(DATA_ROOT)[actor_id])
        try:
            claim = verify_claim(citation, retriever=Retriever(library, store, actor),
                                 client=client, store=store, max_calls=4,
                                 deadline=deadline(180), on_step=on_step)
        except LLMError as error:
            result = {"status": "paused", "error": str(error), "state": {}}
        else:
            verdict = VERDICTS[claim["status"]]
            result = {"status": "finished", "state": {
                "claims": [claim], "stop_reason": "One citation was checked",
                "history": [step("checked a citation", claim["reason"], store=store,
                                 claim=claim["claim"], next=verdict)],
                "report": {"conclusion": f"Citation {verdict}: {claim['reason']}",
                           "citation": verdict}}}
        result["usage"] = store.usage()
        (folder / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        return result
    finally:
        store.close()
