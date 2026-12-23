"""The learning loop around one request, as a LangGraph graph.

recall -> work -> record (and summarise) -> learn

It wraps any way of working from Task 1. Recall and record are the same for every memory
strategy; only the case file strategy learns, and only the summary strategy summarises.
Calls spent on learning or summarising are counted apart from the request's own calls.
"""
from __future__ import annotations

import time
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from . import memory
from .llm import LLMError, generate_with_retry
from .policy import Actor
from .store import Store

REFLECT = """You improve a team of software agents. One of them got an error from a tool.
Write one general rule that would prevent it, as a single sentence starting with "If", under
200 characters, with no names, numbers or quotation marks. Return only the rule."""
UPKEEP_SECONDS = 90
# Part of the case file strategy: without it the agent saved no facts to keep or repair.
SAVE_FACTS = """Before you finish, save with write_memory each date, amount, reference, deadline
or checked finding that later work will need and that is not already saved: one per key, with the
ID of the document that shows it. Correct any saved fact that a newer document changed."""


class Turn(TypedDict, total=False):
    block: str
    stats: dict
    result: dict
    events: list


def run_with_memory(store: Store, actor: Actor, matter: str, goal: str, strategy: str, work,
                    client, *, team: bool = False, on_step=None) -> Turn:
    """Run work(goal with earlier work added) inside the loop and return the finished turn."""
    first = len(store.trace())

    def ask(system: str, text: str) -> str:
        """One upkeep call. A failure here must not spoil a finished answer."""
        try:
            return generate_with_retry(
                client, store, max_calls=store.usage()["model_calls"] + 2,
                deadline=time.time() + UPKEEP_SECONDS, on_step=on_step, system=system,
                messages=[{"role": "user", "text": text}], tools=[], force_tool=None).text or ""
        except LLMError as error:
            store.log("upkeep_failed", reason=str(error))
            return ""

    def recall(_: Turn) -> Turn:
        block, stats = memory.context(store, actor, goal, strategy, every_agent=not team)
        store.set_value("result", None)
        store.set_value("carried_private", stats["private"])
        store.set_value("use_lessons", strategy == "casefile")
        store.log("memory_given", **stats)
        if stats["lessons"]:
            store.log("lessons_given", ids=stats["lessons"])
        return {"block": block, "stats": stats}

    def do_work(turn: Turn) -> Turn:
        parts = [goal, turn["block"]]
        if strategy == "casefile" and actor.can_see_actions(actor.org, matter):
            parts.append(SAVE_FACTS)
        try:
            result = work("\n\n".join(p for p in parts if p))
        finally:
            store.set_value("carried_private", False)
            store.set_value("use_lessons", False)
        return {"result": result, "events": store.trace()[first:]}

    def record(turn: Turn) -> Turn:
        item = memory.record(store, actor, matter, goal, turn["result"], turn["events"])
        before = store.usage()["model_calls"]
        if strategy == "summary" and turn["result"]["outcome"] != "failed":
            memory.summarise(store, item, ask)
        return {"stats": {**turn["stats"],
                          "upkeep_calls": store.usage()["model_calls"] - before}}

    def learn(turn: Turn) -> Turn:
        before = store.usage()["model_calls"]
        memory.learn(store, goal, turn["result"], turn["events"],
                     lambda tool, agent, error: ask(
                         REFLECT, f"Agent: {agent or 'assistant'}\nTool: {tool}\nError: {error}"))
        return {"stats": {**turn["stats"],
                          "upkeep_calls": store.usage()["model_calls"] - before}}

    builder = StateGraph(Turn)
    for name, node in (("recall", recall), ("work", do_work), ("record", record), ("learn", learn)):
        builder.add_node(name, node)
    builder.add_edge(START, "recall")
    builder.add_edge("recall", "work")
    builder.add_edge("work", "record")
    builder.add_conditional_edges("record", lambda _: "learn" if strategy == "casefile" else END,
                                  ["learn", END])
    builder.add_edge("learn", END)
    return builder.compile().invoke({})
