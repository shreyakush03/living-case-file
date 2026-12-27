"""The team of agents: what each one does, may use and may see.

Agents serve the people in story/characters.json; they are not those people. An
agent never has more access than the person who asked, and some have less.
"""
from __future__ import annotations

from dataclasses import replace

from .policy import Actor

# Tools that change something. A step that has one never runs beside another step.
WRITES = {"write_memory", "write_artifact", "prepare_action", "apply_action"}

FILE_TOOLS = ["list_documents", "search_documents", "read_document"]
NOTE_TOOLS = ["read_memory", "list_tasks", "read_artifacts"]
COURT_TOOLS = ["search_judgments", "read_judgment", "read_unit"]

# What each of the eight supplied analyses is useful for (from units/manifest.json).
UNIT_NOTES = {
    "metadata": "case name, court, date, parties",
    "document_type": "whether it is a judgment or an order",
    "ner": "people, organisations, courts, dates and provisions named in it",
    "citations": "other cases it refers to, to follow a line of authority",
    "rhetorical_roles": "which passages are facts, arguments, analysis or ruling",
    "extractive_summaries": "key passages copied from the judgment",
    "abstractive_summaries": "a rewritten summary with links to its claims",
    "conclusions": "the outcome and the passages supporting it",
}

AGENTS = {
    "document_analyst": {
        "job": "Reads this matter's documents, finds the current versions, sets out each side's "
               "account and points out contradictions.",
        "tools": FILE_TOOLS},
    "records_clerk": {
        "job": "Checks saved facts, tasks, approvals and work products, and updates notes "
               "when asked.",
        "tools": NOTE_TOOLS + ["read_document", "write_memory", "write_artifact"]},
    "legal_researcher": {
        "job": "Searches the court library, opens the passages that matter, and keeps what a "
               "court held apart from what a party argued.",
        "tools": COURT_TOOLS},
    "client_coordinator": {
        "job": "Works out what is still needed from the client and words the questions for them.",
        "tools": ["list_documents", "read_document", "prepare_action"],
        # It words text for the client, so it only ever sees what the client may see.
        "clearance": ("matter_shared",)},
    "action_officer": {
        "job": "Manages pending work: prepares reminders, tasks and messages, and applies only "
               "what is approved.",
        "tools": ["list_tasks", "read_document", "prepare_action", "apply_action"]},
    "reviewer": {
        "job": "Checks another agent's findings against the sources and reports anything "
               "unsupported, one-sided or missing.",
        "tools": ["list_documents", "read_document", "search_judgments", "read_judgment"]},
    "drafter": {
        "job": "Researches and drafts a complete answer, then improves it from the reviewer's "
               "comments.",
        "tools": FILE_TOOLS + NOTE_TOOLS + COURT_TOOLS},
}

# The hierarchical pattern: a manager over three leads, each with their own agents.
TEAMS = {
    "facts_team": {"job": "Establishes what the file and saved records show.",
                   "members": ["document_analyst", "records_clerk"]},
    "law_team": {"job": "Finds court authority and checks that it supports the point.",
                 "members": ["legal_researcher", "reviewer"]},
    "client_team": {"job": "Works out what the client must supply and moves pending work on.",
                    "members": ["client_coordinator", "action_officer"]},
}


def team_for(actor: Actor, available) -> dict[str, dict]:
    """The agents that can do anything for this person, with the tools each may use."""
    team = {}
    for name, about in AGENTS.items():
        tools = [t for t in about["tools"] if t in available]
        if not actor.can_execute:
            tools = [t for t in tools if t not in ("prepare_action", "apply_action")]
        if not actor.can_see_actions(actor.org, actor.allowed_matters[0]):  # client representative
            tools = [t for t in tools if t not in ("write_memory", "write_artifact")]
        if name == "action_officer" and not WRITES & set(tools):
            continue  # nothing left that is its job
        if tools:
            team[name] = {**about, "tools": tools}
    return team


def narrowed(actor: Actor, agent: str) -> Actor:
    """The person's own access, cut down further if the agent has a lower clearance."""
    clearance = AGENTS.get(agent, {}).get("clearance")
    if not clearance:
        return actor
    return replace(actor, allowed_visibility=tuple(
        v for v in actor.allowed_visibility if v in clearance))
