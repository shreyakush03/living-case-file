"""Task 2: what a new request is told about earlier work.

Four strategies, all filtered by the same permission check:

recent     the last two exchanges, nothing else (the baseline the task asks for)
full       every earlier exchange
search     the earlier exchanges and saved facts that share most words with the request
casefile   current saved facts with their sources, facts that need rechecking,
           and lessons from earlier mistakes (our proposal)

Nothing here is evidence. The agent still has to open a source before citing it.
"""
from __future__ import annotations

import re

from .policy import Actor, held_back
from .store import Store

STRATEGIES = ("casefile", "recent", "full", "search")
BUDGET = 3000       # characters of earlier work, except for "full"
ANSWER_KEPT = 600   # characters kept of each earlier answer

LESSONS = {
    "evidence_dropped": "List as evidence only documents you opened in this request.",
    "read_first": "Open a judgment at the passage that states the point before citing it.",
    "wrong_id": "Use document IDs exactly as list_documents shows them.",
    "action_blocked": "Before acting, check the approval matches the action and its source is current.",
    "failed": "Keep the work short enough to finish within the call limit.",
}


KINDS = {"compare": ("compare", "account", "brief", "prepare"),
         "research": ("judgment", "authorit", "research", "investigat", "support"),
         "action": ("remind", "task", "send", "approv")}


def kind_of(goal: str) -> str:
    """A rough type of request, from fixed words, so no case facts are stored."""
    text = goal.lower()
    return next((k for k, words in KINDS.items() if any(w in text for w in words)), "other")


def remember(store: Store, actor: Actor, matter: str, goal: str, result: dict,
             events: list[dict]) -> None:
    """Keep the exchange and any lesson. Called once after each request."""
    if store.get_value("private_context"):
        visibility = "lawyer_private"
    elif "team_internal" in actor.allowed_visibility:
        visibility = "team_internal"
    else:
        visibility = "matter_shared"
    opened = {e["output"]["document_id"]: e["output"].get("title", "") for e in events
              if e["type"] == "tool_result" and e.get("tool") == "read_judgment"
              and e.get("status") == "ok"}
    history = store.get_value("history", [])
    history.append({"opened": opened,
                    "org": actor.org, "matter": matter, "visibility": visibility,
                    "goal": goal, "answer": result.get("answer", ""),
                    "outcome": result.get("outcome"),
                    "sources": [_stamp(store, e) for e in result.get("evidence_ids", [])]})
    store.set_value("history", history)

    # Lessons are fixed sentences chosen by what went wrong, so they cannot carry case facts.
    found = {e["type"] for e in events} & LESSONS.keys()
    if any(e["type"] == "tool_result" and "No document" in str(e["output"].get("error", ""))
           for e in events):
        found.add("wrong_id")
    if result.get("outcome") == "failed":
        found.add("failed")
    lessons = store.get_value("lessons", {})
    for name in found:
        lessons[name] = lessons.get(name, 0) + 1
    store.set_value("lessons", lessons)

    # From a clean success keep only the order of tools used, never what they returned.
    clean = result.get("outcome") == "success" and not found and not any(
        e["type"] == "tool_result" and e.get("status") != "ok" for e in events)
    used = list(dict.fromkeys(e["tool"] for e in events
                              if e["type"] == "tool_call" and e["tool"] != "submit_result"))
    if clean and used:
        recipes = store.get_value("recipes", {})
        recipes[kind_of(goal)] = used[:8]
        store.set_value("recipes", recipes)


def _stamp(store: Store, document_id: str) -> str:
    doc = store.document(document_id)
    return f"{document_id}:{doc['version']}" if doc else document_id


def outdated(store: Store, actor: Actor, sources: list) -> list[str]:
    """Which of these sources have since been replaced or removed."""
    found = []
    for source in sources:
        if not isinstance(source, str) or ":" not in source:
            continue  # a person said it, or it is a seeded record
        document_id, version = source.rsplit(":", 1)
        doc = store.document(document_id, version)
        if doc is None:
            found.append(f"{source} (no longer exists)")
        elif replaced := store.superseded_by(doc, actor):
            found.append(f"{source} (replaced by {replaced})")
    return found


def ripple(store: Store, actor: Actor) -> list[dict]:
    """Saved facts, work products and proposals that rest on a source that changed."""
    items = []
    for area in ("memory", "artifacts"):
        for record_id, record in store.records(area, actor).items():
            if changed := outdated(store, actor, record["sources"]):
                items.append({"kind": area, "id": record_id, "because": "; ".join(changed)})
    for proposal in store.proposals(actor):
        if changed := outdated(store, actor, proposal["sources"]):
            items.append({"kind": "proposal", "id": str(proposal["proposal_id"]),
                          "because": "; ".join(changed)})
    return items


def delete(store: Store, actor: Actor, record_id: str) -> bool:
    """Remove one saved fact that this person may see. Other records are untouched."""
    if record_id not in store.records("memory", actor):
        return False
    if not actor.can_see_actions(actor.org, store.record_owner("memory", record_id)["matter"]):
        return False
    with store.db:
        store.db.execute("DELETE FROM records WHERE area='memory' AND record_id=?", (record_id,))
    store.log("memory_deleted", record_id=record_id, actor=actor.actor_id)
    return True


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]{3,}", text.lower())}


def context(store: Store, actor: Actor, goal: str, strategy: str) -> tuple[str, dict]:
    """The block of earlier work to add to a request, and what it cost."""
    if strategy not in STRATEGIES:
        raise ValueError(f"Unknown memory strategy {strategy}")
    history = [h for h in store.get_value("history", []) if actor.can_read(h)]
    # Private notes stay out, so that ordinary work can still be shared with the team.
    facts = {k: r for k, r in store.records("memory", actor).items() if not held_back(r)}

    def exchange(item: dict) -> tuple[str, bool]:
        return (f"Asked: {item['goal']}\nAnswered: {item['answer'][:ANSWER_KEPT]}",
                item["visibility"] == "lawyer_private")

    def fact(record_id: str, record: dict, note: str = "") -> tuple[str, bool]:
        return (f"{record_id}: {record['value']} (from {', '.join(map(str, record['sources']))})"
                f"{note}", record["visibility"] == "lawyer_private")

    if strategy == "recent":
        items = [exchange(h) for h in history[-2:]]
    elif strategy == "full":
        items = [(f"Asked: {h['goal']}\nAnswered: {h['answer']}",
                  h["visibility"] == "lawyer_private") for h in history]
    elif strategy == "search":
        pool = [exchange(h) for h in history] + [fact(k, r) for k, r in facts.items()]
        wanted = _words(goal)
        pool.sort(key=lambda item: -len(wanted & _words(item[0])))
        items = [item for item in pool[:5] if wanted & _words(item[0])]
    else:
        current, stale = [], []
        for record_id, record in facts.items():
            changed = outdated(store, actor, record["sources"])
            if changed:  # name the fact, not its old value, so it is not repeated as true
                stale.append((f"Recheck {record_id}: its source changed: {'; '.join(changed)}",
                              record["visibility"] == "lawyer_private"))
            else:
                current.append(fact(record_id, record))
        lessons = store.get_value("lessons", {})
        learned = [(f"Lesson: {LESSONS[n]}", False)
                   for n in sorted(lessons, key=lessons.get, reverse=True)[:3]]
        wanted = _words(goal)
        earlier = [exchange(h) for h in sorted(
            (h for h in history if not outdated(store, actor, h["sources"])),
            key=lambda h: -len(wanted & _words(h["goal"] + h["answer"])))[:2]]
        if recipe := store.get_value("recipes", {}).get(kind_of(goal)):
            learned.append((f"A similar request went well using, in order: {', '.join(recipe)}",
                            False))
        # Judgments already opened save searching again. They still need reopening to be cited.
        seen = {}
        for h in history:
            for document_id, title in h.get("opened", {}).items():
                seen[document_id] = (title, h["visibility"] == "lawyer_private")
        authorities = [(f"Opened before: {title} ({document_id})", secret)
                       for document_id, (title, secret) in list(seen.items())[-4:]]
        items = stale + learned + current + authorities + earlier

    kept, size, private = [], 0, False
    for text, secret in items:
        if strategy != "full" and size + len(text) > BUDGET:
            continue
        kept.append(text)
        size += len(text)
        private = private or secret
    block = ""
    if kept:
        block = ("Earlier work, for orientation. It is not evidence and may be wrong:\n- "
                 + "\n- ".join(kept))
    return block, {"strategy": strategy, "items": len(kept), "left_out": len(items) - len(kept),
                   "characters": size, "private": private}


def tools_for(strategy: str, names: list[str]) -> list[str]:
    """Only the case file strategy may read saved memory through tools, so strategies differ."""
    if strategy == "casefile":
        return names
    return [n for n in names if n not in ("read_memory", "read_artifacts", "write_memory")]
