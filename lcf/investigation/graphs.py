"""The four strategies, as LangGraph graphs built from shared subgraphs.

retrieve_verify  one search, findings, check
plan_execute     issues, plan, each search in parallel, findings per issue, check
react            the model picks each next action until it stops, then check
challenger       one agent investigates, a second challenges on its own searches, the first looks again

All four end in the same check and the same report step.

auto             the model reads the question and picks: answer from the matter documents,
                 react, challenger, or say it is outside. It is not one of the four compared.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

os.environ["LANGSMITH_TRACING"] = "false"  # nothing leaves this computer but model requests
os.environ["LANGCHAIN_TRACING_V2"] = "false"

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, Send

from ..config import allowed
from ..llm import LLMError
from .checkpoints import open_checkpointer, thread
from .nodes import Deps, nodes, searches_used
from .state import InvestigationState

STRATEGIES = ("retrieve_verify", "plan_execute", "react", "challenger")
AUTO = "auto"


def _chain(names_and_nodes: list) -> object:
    graph = StateGraph(InvestigationState)
    previous = START
    for name, node in names_and_nodes:
        graph.add_node(name, node)
        graph.add_edge(previous, name)
        previous = name
    graph.add_edge(previous, END)
    return graph.compile()


def _research(n: dict):
    """One branch per enquiry, in parallel, within the search budget."""
    def fan_out(state):
        left = state["budget"]["searches"] - searches_used(state)
        return [Send("research_one", {"enquiry": e, "searches_left": left - i})
                for i, e in enumerate(state["enquiries"])] or END

    graph = StateGraph(InvestigationState)
    graph.add_node("research_one", n["research_one"])
    graph.add_conditional_edges(START, fan_out, ["research_one", END])
    graph.add_edge("research_one", END)
    return graph.compile()


def _verify(n: dict):
    """Check claims one by one, saving after each."""
    def more(state):
        return "verify_next" if n["unchecked"](state) else END

    graph = StateGraph(InvestigationState)
    graph.add_node("verify_next", n["verify_next"])
    graph.add_conditional_edges(START, more, ["verify_next", END])
    graph.add_conditional_edges("verify_next", more, ["verify_next", END])
    return graph.compile()


def _auto(deps: Deps, checkpointer=None):
    """Decide first, then do only as much as the question needs.

    An answer from the record that fails the check is not given: the graph researches instead.
    """
    n = nodes(deps)
    graph = StateGraph(InvestigationState)
    for name in ("load_context", "triage", "look_further", "short_report"):
        graph.add_node(name, n[name])
    graph.add_node("check_answer", _verify(n))
    graph.add_node("research", build("react", deps, part=True))
    graph.add_node("contested", build("challenger", deps, part=True))
    graph.add_edge(START, "load_context")
    graph.add_edge("load_context", "triage")
    graph.add_conditional_edges(
        "triage", lambda s: s["route"],
        {"record": "check_answer", "research": "research", "contested": "contested",
         "outside": "short_report"})
    graph.add_conditional_edges(
        "check_answer", lambda s: "short_report" if n["settled"](s) else "look_further",
        ["short_report", "look_further"])
    graph.add_edge("look_further", "research")
    for name in ("research", "contested", "short_report"):
        graph.add_edge(name, END)
    return graph.compile(checkpointer=checkpointer)


def build(strategy: str, deps: Deps, checkpointer=None, part: bool = False):
    """part means the graph runs inside "auto", which has loaded the context already."""
    if strategy == AUTO:
        return _auto(deps, checkpointer)
    if strategy not in STRATEGIES:
        raise ValueError(f"Unknown strategy {strategy}")
    n = nodes(deps)
    graph = StateGraph(InvestigationState)
    for name in ("load_context", "report", "update_memory"):
        graph.add_node(name, n[name] if not (part and name == "load_context") else lambda s: {})
    graph.add_node("verify", _verify(n))
    graph.add_edge(START, "load_context")
    graph.add_edge("report", "update_memory")
    graph.add_edge("update_memory", END)

    if strategy == "retrieve_verify":
        for name in ("retrieve_once", "findings"):
            graph.add_node(name, n[name])
        graph.add_edge("load_context", "retrieve_once")
        graph.add_edge("retrieve_once", "findings")
        graph.add_edge("findings", "verify")
        graph.add_edge("verify", "report")
        return graph.compile(checkpointer=checkpointer)

    graph.add_node("reopen", n["reopen"])
    graph.add_node("human_review", n["human_review"])
    graph.add_node("findings", n["findings"])

    def decide(state):
        if n["may_reopen"](state)[0]:
            return "reopen"
        return "human_review" if n["needs_person"](state) else "report"

    if strategy == "react":
        graph.add_node("choose_action", n["choose_action"])
        graph.add_edge("load_context", "choose_action")
        graph.add_conditional_edges(
            "choose_action", lambda s: "choose_action" if n["keep_going"](s) else "findings",
            ["choose_action", "findings"])
        graph.add_edge("findings", "verify")
        graph.add_conditional_edges("verify", decide, ["reopen", "human_review", "report"])
        graph.add_edge("reopen", "choose_action")
        graph.add_edge("human_review", "findings")
    else:
        graph.add_node("planning", _chain([("identify_issues", n["identify_issues"]),
                                           ("plan", n["plan"])]))
        graph.add_node("research", _research(n))
        graph.add_edge("load_context", "planning")
        graph.add_edge("planning", "research")
        graph.add_edge("reopen", "research")
        graph.add_edge("human_review", "findings")
        if strategy == "plan_execute":
            graph.add_node("findings_by_issue", n["findings_by_issue"])
            graph.add_conditional_edges(
                "research", lambda s: "findings" if s["rounds"] else "findings_by_issue",
                ["findings", "findings_by_issue"])
            graph.add_edge("findings_by_issue", "verify")
            graph.add_edge("findings", "verify")
            graph.add_conditional_edges("verify", decide, ["reopen", "human_review", "report"])
        else:
            graph.add_node("challenge", _chain([("search", n["challenger_search"]),
                                                ("object", n["challenge"])]))
            graph.add_edge("research", "findings")
            graph.add_edge("findings", "verify")
            graph.add_edge("verify", "challenge")
            graph.add_conditional_edges("challenge", decide, ["reopen", "human_review", "report"])
    return graph.compile(checkpointer=checkpointer)


def latest(graph, config: dict) -> dict:
    """The newest saved state. Inside "auto" that is the state of the part still at work."""
    snapshot = graph.get_state(config, subgraphs=True)
    values = snapshot.values
    while inner := next((t.state for t in snapshot.tasks if t.name in ("research", "contested")
                         and getattr(t.state, "values", None)), None):
        snapshot, values = inner, inner.values
    return values


def run(strategy: str, state: dict, deps: Deps, folder: Path | str, *,
        answer: str | None = None) -> dict:
    """Start an investigation, or carry on the one with the same ID.

    Returns status "finished", "needs_review" or "paused", with the state so far.
    """
    saver = open_checkpointer(folder)
    try:
        graph = build(strategy, deps, saver)
        config = {**thread(state["investigation_id"]), "recursion_limit": 100}
        saved = graph.get_state(config)
        if saved.created_at and saved.values.get("strategy") != strategy:
            raise ValueError("That investigation ID belongs to another strategy")
        if answer is not None:
            payload = Command(resume=answer)
        else:
            payload = None if saved.created_at else state
        try:
            if not saved.created_at or saved.next:
                graph.invoke(payload, config)
        except LLMError as error:
            return {"status": "paused", "error": str(error),
                    "state": latest(graph, config) if strategy == AUTO
                    else graph.get_state(config).values}
        after = graph.get_state(config)
        interrupts = [i.value for task in after.tasks for i in task.interrupts]
        if interrupts:
            return {"status": "needs_review", "review": interrupts[0],
                    "state": latest(graph, config) if strategy == AUTO else after.values}
        return {"status": "finished", "state": after.values}
    finally:
        saver.conn.close()


def deadline(seconds: float = 600) -> float:
    return time.time() + allowed(seconds)
