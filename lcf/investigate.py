"""Task 3: three ways to investigate a legal question, each checked the same way.

single_pass  search once, then report
iterative    search and read until satisfied, then report
challenged   iterative, then an opposing counsel agent tries to overturn the report,
             and the investigator looks again if it finds a real contradiction

The check is ordinary code: a claim counts as verified only if its quotation is
really in the document it names and that document was opened during this run.
"""
from __future__ import annotations

import re

from .llm import generate_with_retry
from .store import Store
from .tools import Tools

STRATEGIES = ("single_pass", "iterative", "challenged")
RESEARCH_TOOLS = ("search_judgments", "read_judgment", "read_unit", "read_document")

TEXT = {"type": "string"}
TEXTS = {"type": "array", "items": TEXT}
REPORT = {
    "name": "report", "description": "Give the findings.",
    "parameters": {"type": "object", "properties": {
        "conclusion": {**TEXT, "description": "Answer to the question, with its limits"},
        "claims": {"type": "array", "items": {"type": "object", "properties": {
            "claim": TEXT,
            "kind": {**TEXT, "enum": ["court_holding", "contrary_authority", "party_assertion",
                                      "record_fact"]},
            "document_id": TEXT,
            "quote": {**TEXT, "description": "10 to 40 words copied exactly from that document"},
        }, "required": ["claim", "kind", "document_id", "quote"]}},
        "competing_view": {**TEXT, "description": "The strongest reading the other side could give"},
        "cannot_establish": TEXTS,
        "next_steps": TEXTS,
    }, "required": ["conclusion", "claims", "competing_view", "cannot_establish", "next_steps"]},
}
CHALLENGE = {
    "name": "challenge", "description": "Give your objections.",
    "parameters": {"type": "object", "properties": {
        "objections": {"type": "array", "items": {"type": "object", "properties": {
            "claim_number": {"type": "integer"},
            "problem": TEXT,
            "document_id": TEXT,
            "quote": {**TEXT, "description": "Words copied exactly from a document that cut "
                                             "against the claim, if any"},
        }, "required": ["claim_number", "problem"]}},
        "reopen": {"type": "boolean", "description": "True only if an objection could change the "
                                                     "conclusion and more searching could settle it"},
    }, "required": ["objections", "reopen"]},
}

INVESTIGATOR = """You investigate a legal question for a law firm.

- Search, then open the passages that matter with read_judgment, using the start the search gives.
- Follow cases that a passage relies on when they could change the answer.
- Keep what a court held apart from what a party argued, and record facts apart from assertions.
- Look for the reading that goes the other way, not only support.
- Quote exactly. Never quote or cite from memory.
- If the supplied material cannot answer something, say so.
- Finish by calling report."""

OPPOSING = """You are opposing counsel. Try to defeat the findings you are given.

- Look for authority or wording that limits, qualifies or contradicts each claim.
- Check that each quotation says what the claim says it does.
- A claim stated more broadly than the passage supports is a problem.
- Do not invent objections. If a claim holds, leave it alone.
- Finish by calling challenge."""


def normalise(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def opened_documents(store: Store) -> set[str]:
    return {e["output"].get("document_id") for e in store.trace()
            if e["type"] == "tool_result" and e["status"] == "ok"
            and e["tool"] in ("read_judgment", "read_document")}


def verify(store: Store, tools: Tools, claims: list) -> list[dict]:
    opened = opened_documents(store)
    checked = []
    for claim in claims or []:
        claim = dict(claim)
        document_id = str(claim.get("document_id", "")).split(":")[0]
        quote = normalise(str(claim.get("quote", "")))
        text = None
        if tools.library and document_id in tools.library.judgments:
            text = tools.library.judgments[document_id]["text"]
        elif (doc := store.document(document_id)) and tools.actor.can_read(doc):
            text = doc["text"]
        if text is None:
            claim["check"] = "no such source"
        elif len(quote.split()) < 4 or quote not in normalise(text):
            claim["check"] = "quotation not in source"
        elif document_id not in opened:
            claim["check"] = "source never opened"
        else:
            claim["check"] = "verified"
        checked.append(claim)
    return checked


def converse(store: Store, tools: Tools, client, *, talk: str, system: str, prompt: str,
             finish: dict, calls: int, max_calls: int, deadline: float, profile: str,
             on_step=None) -> dict:
    """One agent, working until it calls its finishing tool or uses its calls."""
    store.add_message(talk, {"role": "user", "text": prompt})
    schemas = [s for s in tools.schemas() if s["name"] in RESEARCH_TOOLS] + [finish]
    for turn in range(calls):
        reply = generate_with_retry(
            client, store, max_calls=max_calls, deadline=deadline, on_step=on_step, system=system,
            messages=store.messages(talk), tools=schemas,
            force_tool=finish["name"] if turn == calls - 1 else None)
        store.add_message(talk, {"role": "assistant", "text": reply.text,
                                 "tool_calls": reply.tool_calls, "raw": reply.raw})
        final = None
        for call in reply.tool_calls:
            if call["name"] == finish["name"]:
                final, result = call["args"], {"status": "noted"}
            else:
                args = dict(call["args"])
                if call["name"] == "search_judgments":
                    args["profile"] = profile  # held fixed so strategies can be compared
                if on_step:
                    on_step(f"{talk.split(':')[-1]}: {call['name']}")
                result = tools.call(call["name"], args)
            store.add_message(talk, {"role": "tool", "id": call["id"], "name": call["name"],
                                     "result": result})
        if final is not None:
            return final
        if not reply.tool_calls:
            store.add_message(talk, {"role": "user", "text": f"Continue, or call {finish['name']}."})
    return {}


def investigate(strategy: str, store: Store, tools: Tools, client, *, question: str,
                deadline: float, profile: str = "plain", max_calls: int = 20,
                on_step=None) -> dict:
    if strategy not in STRATEGIES:
        raise ValueError(f"Unknown strategy {strategy}")
    common = dict(deadline=deadline, profile=profile, max_calls=max_calls, on_step=on_step)
    prompt = question
    if strategy == "single_pass":
        found = tools.call("search_judgments", {"query": question[:300], "profile": profile})
        prompt += f"\n\nSearch results (this is all you get; report now): {found}"
    report = converse(store, tools, client, talk=f"{strategy}:investigator", system=INVESTIGATOR,
                      prompt=prompt, finish=REPORT, calls=1 if strategy == "single_pass" else 8,
                      **common)
    claims = verify(store, tools, report.get("claims"))
    outcome = {"report": {**report, "claims": claims}, "objections": [], "reopened": False,
               "first_conclusion": report.get("conclusion", "")}
    if strategy != "challenged" or not claims:
        return outcome

    listed = "\n".join(
        f"{n}. [{c['check']}] {c['claim']} ({c.get('document_id')}: \"{c.get('quote')}\")"
        for n, c in enumerate(claims, 1))
    attack = converse(
        store, tools, client, talk=f"{strategy}:opposing", system=OPPOSING,
        prompt=f"Question: {question}\nConclusion: {report.get('conclusion')}\nClaims:\n{listed}",
        finish=CHALLENGE, calls=5, **common)
    outcome["objections"] = attack.get("objections", [])
    store.log("challenged", objections=outcome["objections"], reopen=attack.get("reopen"))
    weak = [c for c in claims if c["check"] != "verified"]
    if not (attack.get("reopen") or weak):
        store.log("stopped", reason="no objection or failed check could change the conclusion")
        return outcome

    store.log("reopened", objections=len(outcome["objections"]), failed_checks=len(weak))
    revised = converse(
        store, tools, client, talk=f"{strategy}:revision", system=INVESTIGATOR,
        prompt=(f"{question}\n\nYour earlier findings:\n{listed}\nConclusion: "
                f"{report.get('conclusion')}\n\nOpposing counsel objects: {outcome['objections']}\n"
                "Check the objections, open passages again where needed, and report the revised "
                "findings. Drop or narrow what does not hold."),
        finish=REPORT, calls=5, **common)
    if revised.get("claims"):
        outcome["report"] = {**revised, "claims": verify(store, tools, revised["claims"])}
        outcome["reopened"] = True
    return outcome
