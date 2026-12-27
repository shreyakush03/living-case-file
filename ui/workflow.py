"""The live picture of how a request is understood, planned and carried out.

view() turns what a run saved (its trace and its plan) into plain data. The drawing is a small
component in ui/assets. Nothing here is illustrative: a box exists only if the run made it.
"""
from __future__ import annotations

import re
from pathlib import Path

import streamlit as st

ASSETS = Path(__file__).parent / "assets"
STAGE_OF = {"document_analyst": "evidence", "records_clerk": "evidence", "client_coordinator": "evidence",
            "action_officer": "evidence", "legal_researcher": "law", "reviewer": "check",
            "drafter": "brief"}
TOOL_STAGE = {"list_documents": "evidence", "search_documents": "evidence", "read_document": "evidence",
              "read_memory": "evidence", "list_tasks": "evidence", "read_artifacts": "evidence",
              "search_judgments": "law", "read_judgment": "law", "read_unit": "law",
              "write_memory": "brief", "write_artifact": "brief", "prepare_action": "brief",
              "apply_action": "brief", "submit_result": "brief"}
TOOL_WORDS = {"list_documents": "Listed the papers", "search_documents": "Searched the papers",
              "read_document": "Read", "read_memory": "Looked at saved facts",
              "list_tasks": "Looked at tasks and approvals", "read_artifacts": "Looked at saved work",
              "search_judgments": "Searched the court library", "read_judgment": "Opened judgment",
              "read_unit": "Opened analysis", "write_memory": "Saved a fact",
              "write_artifact": "Saved a work product", "prepare_action": "Proposed an action",
              "apply_action": "Carried out an action", "submit_result": "Handed in the answer"}
APPROACHES = {
    "dynamic": ("Adaptive plan", "Plans the tasks for this request, runs independent ones together and "
                                 "plans again when something changes."),
    "single": ("One assistant", "One assistant does everything itself, one step at a time."),
    "sequential": ("Fixed line", "The same specialists every time, one after another."),
    "parallel": ("All at once", "The same specialists every time, all working at the same time."),
}
PLANS = ("plan", "delegated", "replanned")


def tool_line(event: dict) -> str:
    given = event.get("input") or {}
    what = given.get("query") or given.get("document_id") or ""
    if event["tool"] == "read_unit":
        what = f"{given.get('unit_id', '')} of {what}"
    return f"{TOOL_WORDS.get(event['tool'], event['tool'].replace('_', ' '))} {what}".strip()


def without_codes(text: str) -> str:
    """The planner's reason without the sentences that lean on task and finding codes."""
    kept = [s for s in re.split(r"(?<=[.;])\s+", text) if not re.search(r"\bt\d+(\.\d+)?\b", s)]
    return " ".join(kept).rstrip("; ")


def view(events: list[dict], state: dict | None, approach: str, live: bool = False) -> dict:
    """What the picture shows, from the events of one run and, for an adaptive plan, its saved plan."""
    state = state or {}
    calls: dict[str, list] = {}
    for event in events:
        if event["type"] == "tool_call":
            calls.setdefault(event.get("agent", ""), []).append(event)
    ended = any(e["type"] in ("finished", "stopped_early") for e in events)
    failed = next((e.get("reason", "") for e in events if e["type"] == "stopped_early"), "") or (
        "It could not be finished" if any(
            e["type"] == "brief_not_written" or e["type"] == "finished" and e.get("outcome") == "failed"
            for e in events) else "")
    if approach == "single":
        return {"approach": approach, "head": [], "rows": [], "edges": [], "live": live, "ended": ended,
                "failed": failed, "beads": [{"stage": TOOL_STAGE.get(e["tool"], "evidence"),
                                             "text": tool_line(e)} for e in calls.get("", [])]}
    started = {s for e in events if e["type"] == "wave" for s in e["steps"]}
    finished = {e["step"]: e for e in events if e["type"] == "step_finished"}
    steps = (state.get("plan") or {}).get("steps") or [
        s for e in events if e["type"] in PLANS for s in e["steps"]]
    carried, put_off = set(state.get("carried", [])), state.get("put_off", {})
    postponed = set(state.get("postponed", [])) | {s for e in events if e["type"] == "postponed" for s in e["steps"]}
    done = state.get("done") or {}
    names = {c["id"]: c["name"] for c in state.get("capabilities", [])}
    redone = {s["replaces"]: s["id"] for s in steps if s.get("replaces")}
    nodes = {}
    for step in steps:
        key, report = step["id"], done.get(step["id"]) or finished.get(step["id"])
        points = (report or {}).get("points", [])
        broken = sum(p["now"] == "invalid" for p in points)
        status = ("deferred" if key in postponed and not report else
                  "stale" if broken else "blocked" if report and report["status"] == "blocked" else
                  "reused" if key in carried else "done" if report else
                  "running" if key in started and live else "waiting")
        nodes[key] = {
            "id": key, "title": step.get("title") or step["agent"].replace("_", " ").capitalize(),
            "stage": step.get("stage") or STAGE_OF.get(step["agent"], "evidence"), "status": status,
            "what": step["goal"], "after": step["depends_on"], "round": step.get("round", 0),
            "uses": [names.get(c, c) for c in step.get("capabilities", [])]
            or [t.replace("_", " ") for t in step["tools"]],
            "said": (report or {}).get("findings", ""), "why_not": put_off.get(key, ""),
            "points": [{"text": p["statement"], "standing": p["standing"], "now": p["now"],
                        "note": p["note"] or p["why"]} for p in points],
            "broken": broken, "redoes": step.get("replaces", ""), "redone": redone.get(key, ""),
            "priority": step.get("priority", ""),
            "did": [tool_line(e) for e in calls.get(key if step.get("stage") else step["agent"], [])]}
    # A task sits one row below the lowest task it waits for. A change starts a new part below.
    depth: dict[str, int] = {}

    def level(key: str) -> int:
        if key not in depth:
            above = [d for d in nodes[key]["after"] if d in nodes and nodes[d]["round"] == nodes[key]["round"]]
            depth[key] = 1 + max(map(level, above), default=-1)
        return depth[key]

    rows = []
    replans = {r["round"]: r for r in state.get("replans", [])}
    for part in sorted({n["round"] for n in nodes.values()} | set(replans)):
        if change := replans.get(part):
            effect = change.get("effect") or {}
            rows.append({"change": {"news": change["news"], "reason": without_codes(change["reason"]),
                                    "stands": len(effect.get("valid", [])),
                                    "broken": len(effect.get("invalid", [])),
                                    "look": len(effect.get("reconsider", [])),
                                    "added": len(change["added"]), "put_off": len(change["put_off"])}})
        mine = [k for k, n in nodes.items() if n["round"] == part]
        for number in sorted({level(k) for k in mine}):
            rows.append({"tasks": [nodes[k] for k in mine if level(k) == number]})
    head = []
    if approach == "dynamic":
        found, planned = state.get("capabilities") or [], bool((state.get("plan") or {}).get("reason") or steps)
        used = sum(c.get("decision") == "use" for c in found)
        head = [
            {"stage": "understand", "title": "Understanding", "on": bool(state.get("understanding")),
             "text": state.get("understanding") or "Reading the request"},
            {"stage": "resources", "title": "Resources", "on": bool(found) and planned,
             "text": f"{used} of {len(found)} chosen" if planned and found else "Looking at what is available"},
            {"stage": "plan", "title": "Plan", "on": planned,
             "text": f"{len(steps)} {'task' if len(steps) == 1 else 'tasks'}"
                     + (f" for a {state['scope']} request" if state.get("scope") else "") if planned
             else "Not made yet"}]
    writes = len(steps) > 1 or approach != "dynamic"
    return {"approach": approach, "head": head, "rows": rows, "live": live, "ended": ended, "failed": failed,
            "edges": [[a, n["id"]] for n in nodes.values() for a in n["after"] if a in nodes],
            "beads": [], "writer": writes and bool(steps),
            "writing": live and bool(steps) and not ended and not state.get("planning") and all(
                n["status"] in ("done", "stale", "reused", "blocked", "deferred") for n in nodes.values())}


_DRAW = st.components.v2.component(
    "casebook_workflow", html="<div class='flow' role='group' aria-label='How the request is carried out'></div>",
    css=(ASSETS / "workflow.css").read_text(encoding="utf-8"),
    js=(ASSETS / "workflow.js").read_text(encoding="utf-8"))


def draw(data: dict, key: str, small: bool = False) -> None:
    _DRAW(data={**data, "small": small}, key=key)
