"""What one investigation knows while it runs.

The state is plain data so that LangGraph can save it after every step. The
matter memory is never edited here: a run works on its own copy of the database.
"""
from __future__ import annotations

import sqlite3
import uuid
from pathlib import Path
from typing import Annotated, TypedDict

from ..policy import Actor
from ..store import Store

STATUSES = ("supported", "contradicted", "unsupported", "unresolved")
BUDGET = {"model_calls": 30, "searches": 20, "rounds": 2}


def merge(old: dict | None, new: dict | None) -> dict:
    """Combine what parallel branches found. A later value for the same key wins."""
    return {**(old or {}), **(new or {})}


def append(old: list | None, new: list | None) -> list:
    """Add new entries once. A subgraph hands back the whole list, not only its additions."""
    old = list(old or [])
    return old + [item for item in (new or []) if item not in old]


class InvestigationState(TypedDict, total=False):
    investigation_id: str
    question: str
    matter: str
    actor_id: str
    strategy: str
    profile: str
    budget: dict
    matter_knowledge: str
    issues: list
    plan: list
    evidence: Annotated[dict, merge]          # evidence_id -> passage
    citations: Annotated[dict, merge]         # citation text -> document_id, or None
    claims: list
    contradictions: list
    missing_facts: list
    unavailable: Annotated[list, append]
    previous_findings: Annotated[list, append]
    findings: dict
    own: bool                                 # a person's own question, not an assignment one
    gaps: list                                # what the investigator says it still has to find
    route: str                                # how "auto" decided to handle the question
    enquiries: list                           # searches still to be run this round
    actions: int                              # choices made by the ReAct strategy
    objections: list                          # what the challenger raised
    review_answer: str                        # what a person said when asked
    report: dict
    rounds: int
    history: Annotated[list, append]          # one entry for each step, see step()
    stop_reason: str


def new_state(question: str, *, actor: Actor, matter: str, strategy: str, profile: str,
              budget: dict | None = None, investigation_id: str | None = None,
              matter_knowledge: str = "") -> InvestigationState:
    if not question.strip():
        raise ValueError("The research question is empty")
    if matter not in actor.allowed_matters:
        raise PermissionError("This person may not work on that matter")
    unknown = set(budget or {}) - set(BUDGET)
    if unknown:
        raise ValueError(f"Unknown budget setting: {', '.join(sorted(unknown))}")
    return {
        "investigation_id": investigation_id or uuid.uuid4().hex,
        "question": question.strip(), "matter": matter, "actor_id": actor.actor_id,
        "strategy": strategy, "profile": profile, "budget": {**BUDGET, **(budget or {})},
        "matter_knowledge": matter_knowledge, "issues": [], "plan": [], "evidence": {},
        "citations": {}, "claims": [], "contradictions": [], "missing_facts": [],
        "unavailable": [], "previous_findings": [], "findings": {}, "rounds": 0,
        "enquiries": [], "actions": 0, "objections": [], "review_answer": "", "report": {},
        "history": [], "stop_reason": "",
    }


def step(action: str, why: str, *, store: Store | None = None, **details) -> dict:
    """One trace entry: what was done, why, and what it cost so far.

    Details used: resource, found, claim, contradiction, change, next.
    """
    entry = {"id": uuid.uuid4().hex[:12], "action": action, "why": why, **details}
    if store:
        entry["usage_so_far"] = store.usage()
        store.log("investigation_step", **entry)
    return entry


def isolated_store(folder: Path | str, starting_memory: Path | str | None = None) -> Store:
    """A fresh database for one run, optionally copied from a frozen starting memory.

    Nothing the run writes can reach the original or another run.
    """
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "state.db"
    if path.exists():
        raise FileExistsError(f"{path} already holds a run. Resume it or use a new folder.")
    if starting_memory:
        if not Path(starting_memory).exists():
            raise FileNotFoundError(starting_memory)
        source, target = sqlite3.connect(starting_memory), sqlite3.connect(path)
        with target:
            source.backup(target)
        source.close()
        target.close()
        store = Store(path)
        # The copy keeps the memory, not the earlier run's costs and log.
        with store.db:
            for table in ("trace", "model_calls", "messages"):
                store.db.execute(f"DELETE FROM {table}")
        return store
    return Store(path)
