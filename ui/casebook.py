"""The casebook: the first screen. A lawyer asks, sees how the work is done, and reads what was found.

The work runs on its own thread and saves every step, so this screen only reads what is saved.
Leaving the page or refreshing it does not stop the work.
"""
from __future__ import annotations

import html
import json
import re
import threading
import time
import uuid
from pathlib import Path

import pandas as pd
import streamlit as st

from evals.patterns_eval import strict_checks, tool_scores
from lcf import history
from lcf.config import DATA_ROOT, PROJECT_ROOT, Settings, allowed
from lcf.dynamic import carry_forward, every_point, reopen
from lcf.library import LibraryError
from lcf.llm import LLMError, make_client, make_quick_client
from lcf.orchestrate import run_system, save_brief
from lcf.prompts import firm_system
from lcf.proof import spans
from lcf.store import Store
from lcf.story import client_of, deliver, researcher, updates
from lcf.tools import MATTER_TOOLS, ToolError, Tools

from .flows import diagram
from .results import dark
from .workflow import APPROACHES, draw, view

COMPARED = PROJECT_ROOT / "results/patterns_nvidia"
MODEL_CALLS, TOOL_CALLS, SECONDS = 30, 60, 420  # the same limits as the saved comparison
LIBRARY_OFF = ["search_judgments", "read_judgment"]
UNITS_OFF = ["read_unit"]
TAGS = {"agreed": "Established", "law": "From a judgment", "disputed": "In dispute", "missing": "Missing",
        "one_side": "One side says", "unproved": "Not proved"}
QUESTIONS = ("What is Matter {m} about?", "Identify contradictions between the client accounts.",
             "Which evidence supports our client's position?",
             "Find relevant legal provisions and judgments.", "What information are we missing?",
             "Prepare Matter {m} for our upcoming review meeting.")
VIEWS = ("Brief", "Chronology", "Evidence", "Legal research", "Resources", "Ways compared", "Full trace")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December")


def plain(text: str) -> str:
    """Stop text written by a model from loading images or hiding links.

    A poisoned document could otherwise make the browser send data to a web address.
    """
    return text.replace("\\", "\\\\").replace("[", "\\[")


# --- doing the work ------------------------------------------------------------------
class Stopped(LLMError):
    pass


@st.cache_resource
def desk() -> dict:
    """The one piece of work going on now, for every open page of this app."""
    return {"lock": threading.Lock(), "job": None}


def busy() -> dict | None:
    job = desk()["job"]
    return job if job and job["thread"].is_alive() else None


def runs_of(store: Store, person: str) -> list[dict]:
    return store.get_value(f"casebook:{person}") or []


def keep(store: Store, person: str, record: dict) -> None:
    runs = [r for r in runs_of(store, person) if r["run_id"] != record["run_id"]]
    store.set_value(f"casebook:{person}", [*runs, record][-30:])


def start(file: Path, actor, person: dict, library, goal: str, approach: str, *, carry: str = "",
          again: dict | None = None) -> str:
    """Begin, or go on with, one request. Returns a message if it could not start."""
    try:
        settings = Settings.from_env()
        client, quick = make_client(settings), make_quick_client(settings)
    except LLMError as error:
        return friendly(str(error))
    with desk()["lock"]:
        if busy():
            return "Another request is being worked on. Wait for it, or stop it first."
        store = Store(file)
        used = store.usage()
        record = again or {"run_id": uuid.uuid4().hex, "goal": goal, "approach": approach,
                           "first": store.last_event(), "asked": time.time(), "carry": carry, "seconds": 0,
                           "model_calls": 0, "tool_calls": 0, "tokens": 0, "model": client.model}
        if again:
            reopen(store, record["run_id"])
        elif carry:
            store.set_value(f"carry:{record['run_id']}", carry)
        record.update(status="running", last=None, outcome="", why="")
        store.set_value("result", None)
        store.set_value("actor", actor.to_dict())
        keep(store, actor.actor_id, record)
        store.close()
        job = {"run_id": record["run_id"], "person": actor.actor_id, "said": "Starting", "stop": False,
               "since": time.time(), "before": used, "record": record}
        job["thread"] = threading.Thread(target=work, daemon=True, args=(
            job, file, actor, person, library, client, quick))
        desk()["job"] = job
        job["thread"].start()
    return ""


def work(job: dict, file: Path, actor, person: dict, library, client, quick) -> None:
    store, record, before = Store(file), job["record"], job["before"]

    def progress(text: str) -> None:
        job["said"] = text
        if job["stop"]:
            raise Stopped("Stopped by you", retry=False)

    try:
        tools = Tools(store, actor, available=MATTER_TOOLS, library=library,
                      matter=actor.allowed_matters[0], max_calls=before["tool_calls"] + TOOL_CALLS)
        result = run_system(
            record["approach"], store, tools, client, run_id=record["run_id"], goal=record["goal"],
            max_model_calls=before["model_calls"] + MODEL_CALLS, deadline=time.time() + allowed(SECONDS),
            on_step=progress, system_prompt=firm_system(person["name"], person["role"]), quick_client=quick)
        record.update(status="finished", outcome=result["outcome"], answer=result["answer"],
                      evidence=result["evidence_ids"])
        if result["outcome"] == "failed":
            events = store.trace(record["first"])
            record.update(status="stopped", why=next(
                (e["reason"] for e in reversed(events)
                 if e["type"] in ("stopped_early", "brief_not_written")), result["answer"]))
        state = store.get_value(f"plan:{record['run_id']}") or {}
        if record["approach"] == "dynamic" and result["outcome"] == "success" and len(
                state["plan"]["steps"]) > 1:
            carry_forward(tools, result, state)
            record["kept"] = True
    except Exception as error:  # the page must be able to say what happened, whatever it was
        store.log("stopped_early", run_id=record["run_id"], reason=str(error))
        record.update(status="stopped", why=str(error))
    finally:
        now = store.usage()
        spent = {k: (now[k] or 0) - (before[k] or 0) for k in ("model_calls", "tool_calls", "input_tokens",
                                                               "output_tokens")}
        seconds = time.time() - job["since"]
        record.update(last=store.last_event(), seconds=record["seconds"] + seconds,
                      model_calls=record["model_calls"] + spent["model_calls"],
                      tool_calls=record["tool_calls"] + spent["tool_calls"],
                      tokens=record["tokens"] + spent["input_tokens"] + spent["output_tokens"])
        keep(store, actor.actor_id, record)
        history.add(PROJECT_ROOT / "results/patterns/history.csv", [{
            **spent, "source": "casebook", "case": "asked on screen", "pattern": record["approach"],
            "model": client.model, "person": actor.actor_id, "outcome": record["outcome"] or record["status"],
            "seconds": round(seconds, 1)}])
        store.close()


def friendly(why: str) -> str:
    """What went wrong, for a lawyer. The exact message stays in the full trace."""
    text = why.lower()
    if "stopped by you" in text:
        return "You stopped this request. What was finished is kept."
    if "per day" in text or "quota" in text:
        return "The model has reached its daily allowance. What was finished is kept; carry on later."
    if "time limit" in text:
        return "It ran out of time. What was finished is kept, so you can carry on from here."
    if "call limit" in text:
        return "It used all the model calls allowed for one request. What was finished is kept."
    if "key" in text and ("missing" in text or "set" in text):
        return "The model is not set up yet. Add its key to the .env file, then ask again."
    if "http" in text or "timed out" in text or "connection" in text or "reach" in text:
        return "The model service is not answering at the moment. What was finished is kept."
    return "Something stopped this request. What was finished is kept. The full trace has the details."


# --- names a lawyer would use -----------------------------------------------------------
def paper(name: str, matter: str) -> str:
    short = re.sub(rf"^matter-{re.escape(matter)}-", "", name, flags=re.I)
    return short.replace("-", " ").capitalize()


def named(text: str, matter: str) -> str:
    """The text with each paper's file name put the way the screen shows it."""
    return re.sub(rf"\bmatter-{re.escape(matter)}-[a-z0-9-]*[a-z0-9]", lambda m: paper(m[0], matter), text, flags=re.I)


def source_label(source: dict, matter: str) -> str:
    if source.get("law"):
        return source.get("title") or source["document_id"]
    where = f", para {source['where']}" if source.get("where") else ""
    return f"{paper(source['document_id'], matter)} {source['version']}{where}"


STYLE = """<style>
.cb {--ok:#2f6b3a;--law:#8c2f39;--no:#9a4a00;--gap:#3f5f9c;--mute:#5d6068;--rule:rgba(90,80,60,.28);line-height:1.5}
.cb.dark {--ok:#86cb8f;--law:#ec8f99;--no:#e8a765;--gap:#93b5ee;--mute:#a9abb3;--rule:rgba(220,215,200,.25)}
.cb ul,.cb ol{list-style:none;margin:0;padding:0}
.cb li{padding:.55rem 0;border-top:1px solid var(--rule);overflow-wrap:anywhere}
.cb li:first-child{border-top:0;padding-top:0}
.cb p{margin:.1rem 0 .15rem}
.cb .tag{font-size:.78rem;font-weight:600;color:var(--mute)}
.cb .agreed{color:var(--ok)}.cb .law{color:var(--law)}.cb .disputed{color:var(--no)}.cb .missing{color:var(--gap)}
.cb details{font-size:.88rem;color:var(--mute)}
.cb summary{cursor:pointer}
.cb summary:focus-visible{outline:2px solid currentColor;outline-offset:2px}
.cb blockquote{margin:.35rem 0;padding:.1rem 0 .1rem .8rem;border-left:3px solid var(--rule);color:inherit;font-style:italic}
.cb .note{font-size:.86rem;color:var(--mute)}
.cb .sides{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(16rem,100%),1fr));gap:.4rem 1.6rem}
.cb .sides h5{margin:.3rem 0 0;font-size:.88rem;padding:0}
.cb .times li{display:grid;grid-template-columns:9.5rem 1fr;gap:0 1.2rem}
.cb .times time{font-weight:600;font-variant-numeric:tabular-nums}
.cb .gone{text-decoration:line-through;opacity:.75}
.cb .page{white-space:pre-wrap;max-width:100ch}
.cb mark{background:rgba(214,170,60,.38);color:inherit;padding:0 .1em}
@media(max-width:640px){.cb .times li{grid-template-columns:1fr}}
</style>"""


def shown(body: str) -> None:
    """Our own markup. Every piece of matter or model text in it has been escaped."""
    st.html(f"{STYLE}<div class='cb{' dark' if dark() else ''}'>{body}</div>")


esc = html.escape


def proof_of(point: dict, matter: str) -> str:
    found = [s for s in point["sources"] if s["found"]]
    if not found:
        return ""
    names = " and ".join(dict.fromkeys(source_label(s, matter) for s in found))
    quotes = "".join(f"<blockquote>\u201c{esc(s['quote'])}\u201d</blockquote>"
                     f"<div>{esc(source_label(s, matter))}</div>" for s in found)
    return f"<details><summary>{esc(names)}</summary>{quotes}</details>"


WHO_SPEAKS = "These words are in the judgment. Check whether the court is ruling or repeating what a party said."


def words_before(text: str, quote: str, size: int = 400) -> str:
    """What the judgment says just before a quotation, so a reader can tell who is speaking."""
    at = text.find(quote)
    if at < 1:
        return ""
    start = max(0, at - size)
    return ("..." if start else "") + " ".join(text[start:at].split())


def finding(point: dict, matter: str) -> str:
    tag = "Needs another look" if point["now"] == "reconsider" else TAGS[point["standing"]]
    why = point.get("doubt") and f"Doubt raised: {point['doubt']}" or point["note"] or point["why"]
    return (f"<li><span class='tag {point['standing']}'>{tag}</span><p>{esc(point['statement'])}</p>"
            + (f"<p class='note'>{esc(named(why, matter))}</p>" if why else "")
            + (f"<p class='note'>{WHO_SPEAKS}</p>" if point["standing"] == "law" else "") + proof_of(point, matter) + "</li>")


def listed(items: list[str], first: int = 4) -> None:
    shown(f"<ul>{''.join(items[:first])}</ul>")
    if len(items) > first:
        with st.expander(f"Show {len(items) - first} more"):
            shown(f"<ul>{''.join(items[first:])}</ul>")


def sorted_points(state: dict) -> tuple[list, list, list]:
    """Established, uncertain and no longer valid, in the order a lawyer needs them."""
    points = list(every_point(state).values()) if state.get("done") else []
    gone = [p for p in points if p["now"] == "invalid"]
    sure = [p for p in points if p["now"] == "valid" and p["standing"] in ("agreed", "law") and not p.get("doubt")]
    order = ("disputed", "missing", "one_side", "agreed", "law", "unproved")
    rest = sorted((p for p in points if p not in gone and p not in sure),
                  key=lambda p: order.index(p["standing"]))
    return sure, rest, gone


# --- the screen ----------------------------------------------------------------------------
def casebook_screen(file: Path, actor, person: dict, people: dict, library) -> None:
    matter = actor.allowed_matters[0]
    helper = researcher(people, matter)
    ask = (f"{helper['name']}, prepare" if helper and helper["actor_id"] != actor.actor_id else "Prepare")
    st.session_state.setdefault(
        "casebook-goal", f"{ask} Matter {matter} for our upcoming review. Identify the disputed facts, examine "
        "the available evidence, research the relevant legal issues, and highlight anything we still need "
        "from the client.")
    if client := client_of(people, matter):
        store = Store(file)
        if store.get_value("client") != client:
            store.set_value("client", client)
        store.close()
    job = busy()
    mine = bool(job and job["person"] == actor.actor_id)
    st.fragment(run_every=2 if mine else None)(board)(file, actor, person, library, matter, mine)


def use_question() -> None:
    if chosen := st.session_state.get("casebook-question"):
        st.session_state["casebook-goal"] = chosen
        st.session_state["casebook-question"] = None


def board(file: Path, actor, person: dict, library, matter: str, was_busy: bool) -> None:
    job = busy()
    if was_busy and not job:
        st.rerun()  # finished: draw the whole page once more and stop asking
    store = Store(file)
    try:
        runs = runs_of(store, actor.actor_id)
        if st.session_state.pop("casebook-newest", False):  # set by a button drawn after the list below
            st.session_state["casebook-run"] = None
        picked = st.session_state.get("casebook-run")
        record = next((r for r in runs if r["run_id"] == picked), runs[-1] if runs else None)
        live = bool(job and record and job["run_id"] == record["run_id"])
        if record and record["status"] == "running" and not live:  # the app closed while it worked
            record = {**record, "status": "stopped", "why": "The app was closed while this was being worked on",
                      "last": None}
        events, state = [], {}
        if record:
            events = [e for e in store.trace(record["first"]) if not record["last"] or e["seq"] <= record["last"]]
            state = (store.get_value(f"plan:{record['run_id']}")
                     or store.get_value(f"preview:{record['run_id']}") or {})
        left, right = st.columns([5, 6], gap="large")
        with left:
            asking(file, actor, person, library, matter, job, runs)
            if record:
                panels(record, state, live, matter)
        with right:
            handling(file, store, actor, person, library, matter, job, live, record, events, state)
        if record and not live:
            more(store, actor, library, matter, record, events, state)
    finally:
        store.close()


def asking(file, actor, person, library, matter, job, runs) -> None:
    goal = st.text_area("What do you need on this matter?", key="casebook-goal", height=150)
    questions = [q.format(m=matter) for q in QUESTIONS]
    if runs:  # once there is work to read, keep the questions out of its way
        st.selectbox("Or choose a question", questions, index=None, key="casebook-question",
                     on_change=use_question, placeholder="Common questions on a matter")
    else:
        st.pills("Or choose a question", questions, key="casebook-question", on_change=use_question, wrap=True)
    approach = st.segmented_control("Way of working", list(APPROACHES), default="dynamic", required=True,
                                    key="casebook-approach", wrap=True, format_func=lambda a: APPROACHES[a][0],
                                    help="The adaptive plan is the usual choice. The others are there to compare.")
    with st.container(horizontal=True, vertical_alignment="center"):
        if st.button("Start", type="primary", icon=":material/play_arrow:", disabled=bool(job) or not goal.strip()):
            if problem := start(file, actor, person, library, goal.strip(), approach):
                st.session_state["casebook-problem"] = problem
            st.session_state["casebook-newest"] = True
            st.rerun()
        if job:
            if job["person"] != actor.actor_id:
                st.caption("A colleague's request is being worked on.")
            elif st.button("Stop", icon=":material/stop:", disabled=job["stop"]):
                job["stop"] = True
                st.rerun()
    if problem := st.session_state.pop("casebook-problem", None):
        st.warning(problem)
    if len(runs) > 1 and not job:
        names = {r["run_id"]: r for r in reversed(runs)}
        with st.popover("Earlier requests", icon=":material/history:"):
            st.radio("Open one again", list(names), key="casebook-run", index=0, format_func=lambda i: (
                f"{names[i]['goal'][:70]}{'...' if len(names[i]['goal']) > 70 else ''} "
                f"({APPROACHES[names[i]['approach']][0].lower()})"))


def panels(record: dict, state: dict, live: bool, matter: str) -> None:
    if record["approach"] != "dynamic":
        st.subheader("The answer")
        st.caption("This way of working hands in one written answer. Only the adaptive plan keeps each "
                   "finding apart with its source.")
        if live:
            st.markdown("The answer appears here when the work is done.")
        elif record.get("answer"):
            st.markdown(plain(record["answer"]))
        return
    sure, rest, gone = sorted_points(state)
    if sure or rest:
        st.caption("Open a source to read the words behind a finding. Code checked that those words are in the "
                   "paper. Whether they bear the finding out is for you to judge.")
    st.subheader("Established findings")
    if sure:
        listed([finding(p, matter) for p in sure])
    else:
        st.caption("Findings appear here as each task ends." if live and not state.get("done") else
                   "Nothing is agreed by both sides or supported by a judgment yet.")
    st.subheader("Disputed or uncertain")
    if rest:
        listed([finding(p, matter) for p in rest])
    else:
        st.caption("Nothing so far.")
    if gone:
        with st.expander(f"No longer relied on ({len(gone)})"):
            shown("<ul>" + "".join(
                f"<li><p class='gone'>{esc(p['statement'])}</p><p class='note'>{esc(named(p['note'], matter))}</p></li>"
                for p in gone) + "</ul>")
    st.subheader("Recommended next actions")
    if actions := state.get("actions"):
        points = every_point(state)
        shown("<ol>" + "".join(
            f"<li><p><b>{number}. {esc(str(a['action']))}</b></p><p class='note'>"
            + esc(" ".join(filter(None, [f"For {a['who']}." if a.get("who") else "", str(a.get("why") or "")])))
            + "</p>" + "".join(proof_of(points[i], matter) for i in a["points"][:2] if i in points) + "</li>"
            for number, a in enumerate(actions, 1)) + "</ol>")
    else:
        st.caption("These come with the finished brief." if live else
                   "None. A short question like this does not call for any." if record["outcome"] == "success"
                   else "None yet, because the brief was not finished.")


def handling(file, store, actor, person, library, matter, job, live, record, events, state) -> None:
    st.subheader("How it is being handled" if live else "How it was handled" if record else "How it will be handled")
    if not record:
        way = st.session_state.get("casebook-approach") or "dynamic"
        st.markdown(APPROACHES[way][1])
        picture, says = diagram(way)
        st.mermaid_chart(picture, alt=says, width="content")
        st.caption("This is only the general shape. Press Start and the real tasks appear here as they are "
                   "planned.")
        st.markdown("**On file**")
        st.markdown("\n".join(f"- {plain(paper(d['doc_id'], matter))} {d['version']}" for d in store.documents(actor)))
        return
    st.caption(f"{APPROACHES[record['approach']][0]}: \u201c{plain(record['goal'][:120])}"
               f"{'...' if len(record['goal']) > 120 else ''}\u201d")
    if live:
        st.markdown(f":material/hourglass_top: {plain(job['said'])}")
    elif record["status"] == "stopped":
        st.warning(friendly(record["why"]))
        if not job and st.button("Carry on from here", icon=":material/resume:"):
            st.session_state["casebook-problem"] = start(
                file, actor, person, library, record["goal"], record["approach"], again=dict(record))
            st.session_state["casebook-newest"] = True
            st.rerun()
    draw(json.loads(named(json.dumps(view(events, state, record["approach"], live)), matter)), key=f"flow-{record['run_id']}")
    if live:
        now = store.usage()
        st.caption(f"{now['model_calls'] - job['before']['model_calls']} of {MODEL_CALLS} model calls, "
                   f"{time.time() - job['since']:.0f} seconds")
    else:
        st.caption(f"{record['model_calls']} model calls, {record['tool_calls']} uses of a resource, "
                   f"{record['seconds']:.0f} seconds, {record['model']}")
        steps = (state.get("plan") or {}).get("steps", [])
        if record["approach"] == "dynamic" and len(steps) < 2 and record.get("answer"):
            st.subheader("The answer")  # a short request: give it at once, not further down
            st.markdown(plain(record["answer"].partition("**Sources**")[0].strip()))
    changes(file, store, actor, person, library, matter, job, live, record, state)


def changes(file, store, actor, person, library, matter, job, live, record, state) -> None:
    """New papers, a lost resource or less time, during the work or after it."""
    papers = [[d["doc_id"], d["version"]] for d in store.documents(actor)]
    offline = store.get_value("offline_tools") or []
    new = [p for p in papers if p not in state.get("seen", papers)]
    moved = sorted(offline) != state.get("offline", sorted(offline))
    if not live and record["status"] == "finished" and (new or moved):
        with st.container(border=True):
            what = [f"{paper(n, matter)} {v} has arrived" for n, v in new] or ["What is available has changed"]
            st.markdown(f"**Since this review:** {plain('; '.join(what))}.")
            if st.button("Update this review", type="primary", icon=":material/update:", disabled=bool(job)):
                st.session_state["casebook-problem"] = start(
                    file, actor, person, library, record["goal"], "dynamic", carry=record["run_id"])
                st.session_state["casebook-newest"] = True
                st.rerun()
            st.caption("Only the work this affects is done again.")
    with st.popover("Something has changed", icon=":material/bolt:"):
        st.caption("Tell the assistant now. It takes it into account before its next task." if live
                   else "Add it here, then update the review.")
        coming = next((u["documents"] for u in updates(DATA_ROOT)
                       if any(not store.document(*d) for d in u["documents"])), None)
        if coming:
            names = ", ".join(f"{paper(n, matter)} {v}" for n, v in coming)
            if st.button(f"New papers arrive: {names}", icon=":material/mail:"):
                deliver(store, DATA_ROOT, coming)
                st.rerun()
        else:
            st.caption("All the supplied papers have arrived.")
        said = st.text_area("Or paste a message from the client", key="casebook-message", height=90)
        if st.button("Add the message", disabled=not said.strip()):
            store.add_document(doc_id=f"client-message-{uuid.uuid4().hex[:4]}", text=said.strip(), org=actor.org,
                               matter=matter, visibility="matter_shared", kind="client_message")
            st.rerun()
        for words, tools in (("The court library is unavailable", LIBRARY_OFF),
                             ("The saved analyses of judgments are unavailable", UNITS_OFF)):
            off = set(tools) <= set(offline)
            if st.toggle(words, value=off, key=f"casebook-off-{tools[0]}") != off:
                store.set_value("offline_tools", [t for t in offline if t not in tools] + ([] if off else tools))
                st.rerun()
        if live and record["approach"] == "dynamic":
            with st.container(horizontal=True):
                for minutes in (3, 5):
                    if st.button(f"I need it in {minutes} minutes"):
                        store.set_value(f"hurry:{record['run_id']}", time.time() + minutes * 60)
                        st.rerun()
        if record["approach"] != "dynamic":
            st.caption("Only the adaptive plan adjusts. The other ways of working have to start again.")


# --- the other views ----------------------------------------------------------------------------
def more(store, actor, library, matter, record, events, state) -> None:
    st.space("medium")
    chosen = st.segmented_control("Look closer", VIEWS, default="Brief", required=True, key="casebook-view")
    if chosen == "Brief":
        brief_view(store, actor, matter, record, state)
    elif chosen == "Chronology":
        chronology_view(store, actor, matter)
    elif chosen == "Evidence":
        evidence_view(store, actor, matter, state)
    elif chosen == "Legal research":
        law_view(library, events, state, matter)
    elif chosen == "Resources":
        resources_view(events, state, record)
    elif chosen == "Ways compared":
        compare_view()
    else:
        st.caption("Every step as it was saved, for checking.")
        st.dataframe([{"Time": e["at"][11:19], "Step": e["type"].replace("_", " "), "Details": json.dumps(
            {k: v for k, v in e.items() if k not in ("seq", "at", "type")}, ensure_ascii=False)[:400]}
            for e in events], hide_index=True, alt="Every saved step of this request")
        st.download_button("Download the trace", json.dumps(events, indent=2, ensure_ascii=False),
                           "trace.json", "application/json", on_click="ignore")


def brief_view(store, actor, matter, record, state) -> None:
    if not record.get("answer") or record["outcome"] == "failed" and not state.get("actions") and not any(
            p["now"] != "invalid" for p in (every_point(state).values() if state.get("done") else [])):
        st.caption("The brief was not finished. Any findings are kept above, and you can carry on from there.")
        return
    text, _, sources = record["answer"].partition("**Sources**")
    main, side = st.columns([3, 2], gap="large")
    with main:
        st.markdown(plain(named(text.strip(), matter)) or "The findings are listed beside this.")
    with side:
        if sources.strip():
            st.markdown("**Sources**")
            st.caption("Written by code from quotations it found in the papers.")
            st.markdown(plain(named(sources.strip(), matter)))
        elif record.get("evidence"):
            st.markdown("**Papers relied on**")
            st.markdown("\n".join(f"- {plain(paper(e, matter))}" for e in record["evidence"]))
    with st.container(horizontal=True, vertical_alignment="center"):
        st.download_button("Download the brief", record["answer"], "preliminary_brief.md", "text/markdown",
                           icon=":material/download:", on_click="ignore")
        if record.get("kept"):
            st.caption("Kept with its plan as the matter's preliminary brief. Later work starts from it.")
        elif record["outcome"] == "success" and actor.can_see_actions(actor.org, matter) and st.button(
                "Keep it as the preliminary brief"):
            tools = Tools(store, actor, available=MATTER_TOOLS, matter=matter, max_calls=0)
            try:
                if state.get("capabilities"):
                    carry_forward(tools, {"answer": record["answer"], "evidence_ids": record["evidence"]}, state)
                else:
                    save_brief(tools, {"answer": record["answer"], "evidence_ids": [
                        e for e in record["evidence"] if store.document(e)]}, [])
                keep(store, actor.actor_id, {**record, "kept": True})
                st.rerun()
            except ToolError as error:
                st.warning(str(error))


def sentences(text: str) -> list[tuple[str, str]]:
    """(paragraph mark, sentence) for a paper, with lines joined up again."""
    found, mark = [], ""
    for block in re.split(r"\n(?=\s*\[?[A-Z]\d{1,3}[\].])|\n\s*\n", text):
        if start_ := re.match(r"\s*\[?([A-Z]\d{1,3})[\].]\]?\s*", block):
            mark, block = start_[1], block[start_.end():]
        found += [(mark, s) for s in re.split(r"(?<=[.?!])\s+(?=[A-Z])", " ".join(block.split())) if s]
    return found


def chronology_view(store, actor, matter) -> None:
    st.caption("Every date written in full in the papers, with the sentence it stands in. Taken from the papers "
               "by code, not by the model. A date shows what a paper says, not that it is true.")
    pattern = re.compile(rf"\b(\d{{1,2}}) ({'|'.join(MONTHS)}) (\d{{4}})\b")
    rows: dict[tuple, list[str]] = {}
    docs = store.documents(actor)
    now = {d["doc_id"]: d for d in docs}  # the latest version comes last
    for doc in docs:
        current = {s for _, s in sentences(now[doc["doc_id"]]["text"])}
        for mark, sentence in sentences(doc["text"]):
            old = doc is not now[doc["doc_id"]]
            if old and sentence in current:
                continue
            for day, month, year in dict.fromkeys(pattern.findall(sentence)):
                where = source_label({"document_id": doc["doc_id"], "version": doc["version"], "where": mark}, matter)
                rows.setdefault((int(year), MONTHS.index(month) + 1, int(day)), []).append(
                    f"<p class='{'gone' if old else ''}'>{esc(sentence)}</p><p class='note'>{esc(where)}"
                    f"{'. This version has been replaced' if old else ''}</p>")
    if not rows:
        st.caption("No dated events in the papers you can read.")
        return
    shown("<ul class='times'>" + "".join(
        f"<li><time>{d} {MONTHS[m - 1]} {y}</time><div>{''.join(rows[y, m, d])}</div></li>"
        for y, m, d in sorted(rows)) + "</ul>")


def evidence_view(store, actor, matter, state) -> None:
    points = [p for p in every_point(state).values()] if state.get("done") else []
    clashes = [p for p in points if p["standing"] == "disputed" and p["now"] != "invalid"]
    st.markdown("#### Where the accounts conflict")
    if clashes:
        body = ""
        for point in clashes:
            sides = "".join(f"<div><h5>{esc(source_label(s, matter))}</h5><blockquote>\u201c{esc(s['quote'])}\u201d"
                            "</blockquote></div>" for s in point["sources"] if s["found"])
            body += f"<li><p><b>{esc(point['statement'])}</b></p><div class='sides'>{sides}</div></li>"
        shown(f"<ul>{body}</ul>")
    else:
        st.caption("This request found no conflict. Ask for contradictions between the accounts to look for them.")
    replaced = [(d, new) for d in store.documents(actor) for new in [store.document(d["doc_id"])]
                if new["version"] != d["version"]]
    if replaced:
        st.markdown("#### What changed in a corrected paper")
        body = ""
        for old, new in replaced:
            before, after = sentences(old["text"]), sentences(new["text"])
            lost = [s for s in before if s[1] not in {x for _, x in after}]
            added = [s for s in after if s[1] not in {x for _, x in before}]
            body += (f"<li><p><b>{esc(paper(old['doc_id'], matter))}, {old['version']} to {new['version']}</b></p>"
                     "<div class='sides'>" + "".join(
                         f"<div><h5>{title}</h5>" + "".join(f"<p>{esc(f'{m}. ' if m else '')}{esc(s)}</p>"
                                                            for m, s in lines) + "</div>"
                         for title, lines in (("Before", lost), ("Now", added))) + "</div></li>")
        shown(f"<ul>{body}</ul>")
    gaps = [p for p in points if p["standing"] == "missing" and p["now"] != "invalid"]
    if gaps:
        st.markdown("#### Not on file")
        shown("<ul>" + "".join(finding(p, matter) for p in gaps) + "</ul>")
    st.markdown("#### Open a paper")
    docs = {f"{paper(d['doc_id'], matter)} {d['version']}": d for d in store.documents(actor)}
    if not docs:
        st.caption("There are no papers you can read.")
        return
    doc = docs[st.selectbox("Paper", list(docs), key="casebook-paper")]
    places = sorted({p for point in points for s in point["sources"] if s["found"] and s["document_id"] == doc["doc_id"]
                     for p in spans(doc["text"], s["quote"])[:1]})
    text, at = "", 0
    for first, last in places:
        if last <= at:
            continue
        first = max(first, at)
        text += esc(doc["text"][at:first]) + f"<mark>{esc(doc['text'][first:last])}</mark>"
        at = last
    st.caption("Highlighted words are quoted by a finding." if places else "No finding quotes this paper.")
    shown(f"<div class='page'>{text}{esc(doc['text'][at:])}</div>")


def law_view(library, events, state, matter) -> None:
    points = [p for p in every_point(state).values() if p["standing"] == "law"] if state.get("done") else []
    used: dict[str, list] = {}
    for point in points:
        for source in point["sources"]:
            if source["law"] and source["found"]:
                used.setdefault(source["document_id"], []).append((point, source))
    st.markdown("#### Judgments relied on")
    if used:
        body = ""
        for name, found in used.items():
            judgment = library.judgment(name)
            about = library.describe(name)
            facts = ", ".join(str(v) for v in (judgment.get("decision_date"), about.get("court"),
                                               about.get("document_type"), name) if v)
            body += f"<li><p><b>{esc(judgment['title'])}</b></p><p class='note'>{esc(facts)}</p>" + "".join(
                f"<p>{esc(p['statement'])}</p><blockquote>\u201c{esc(s['quote'])}\u201d</blockquote>"
                + (f"<details><summary>Read what comes just before</summary><p class='note'>{esc(before)}</p></details>"
                   if (before := words_before(judgment["text"], s["quote"])) else "")
                for p, s in found) + "</li>"
        shown(f"<ul>{body}</ul>")
        st.caption(WHO_SPEAKS + " The code cannot tell the difference.")
        st.caption("The court and the type of document come from the supplied annotations, which are machine-made. "
                   "Read the judgment before you rely on it.")
    else:
        st.caption("This request relied on no judgment.")
    calls = [e for e in events if e["type"] == "tool_call"]
    searches = list(dict.fromkeys(e["input"].get("query", "") for e in calls if e["tool"] == "search_judgments"))
    opened = [d for d in dict.fromkeys(e["input"].get("document_id", "") for e in calls
                                       if e["tool"] == "read_judgment") if d not in used]
    if searches:
        st.markdown("#### What was searched for")
        st.markdown("\n".join(f"- {plain(s)}" for s in searches))
    if opened:
        st.markdown("#### Opened but not relied on")
        names = []
        for name in opened:
            try:
                names.append(f"- {plain(library.judgment(name)['title'])}")
            except LibraryError:
                continue
        st.markdown("\n".join(names))


def resources_view(events, state, record) -> None:
    found = state.get("capabilities")
    if not found:
        st.caption(f"\u201c{APPROACHES[record['approach']][0]}\u201d does not choose its resources: "
                   "it is given the same ones for every request. This is what it used.")
        used = pd.Series([e["tool"].replace("_", " ") for e in events if e["type"] == "tool_call"]).value_counts()
        st.table([{"Resource": k.capitalize(), "Times used": int(v)} for k, v in used.items()])
        return
    calls = [e for e in events if e["type"] == "tool_call"]
    points = [p for p in every_point(state).values() if p["standing"] != "unproved"]

    def came_of_it(item: dict) -> str:
        if item["id"].startswith("unit:"):
            times = sum(e["tool"] == "read_unit" and e["input"].get("unit_id") == item["id"][5:] for e in calls)
            return f"Opened {times} {'time' if times == 1 else 'times'}" if times else "Chosen, but never opened"
        times = sum(e["tool"] in item["tools"] for e in calls)
        law = item["id"] == "judgments"
        behind = sum(any(s["found"] and s["law"] == law for s in p["sources"]) for p in points)
        if item["id"] not in ("documents", "judgments"):
            return f"Used {times} times" if times else "Chosen, but never used"
        return (f"Used {times} {'time' if times == 1 else 'times'}, behind {behind} "
                f"{'finding' if behind == 1 else 'findings'}") if times else "Chosen, but never used"

    st.caption(f"{len(found)} resources were found for this matter. The plan decided on each one, and code checked "
               "what was really used.")
    for decision, title, icon in (("use", "Chosen", "check_circle"), ("reject", "Considered and rejected", "block"),
                                  ("unavailable", "Not available", "cloud_off"),
                                  ("not_needed", "Not needed for this request", "remove_circle_outline")):
        rows = [c for c in found if c.get("decision") == decision]
        if rows:
            st.markdown(f"#### :material/{icon}: {title}")
            st.table([{"Resource": c["name"], "Why": c["reason"],
                       **({"What came of it": came_of_it(c)} if decision == "use" else {})} for c in rows])


CASES = {"lookup": "Simple: one fact from the file", "brief": "Complex: prepare the matter for review",
         "arrival": "Complex, with a corrected paper arriving during the work"}
NEEDS = {"brief": ("facts", "law"), "arrival": ("facts", "law", "correction"), "lookup": ("facts",)}
TRADE = {
    "dynamic": ("Work that differs from request to request, or may change on the way.",
                "Planning takes a model call and time before any work starts."),
    "single": ("Short questions, and long ones when cost matters most.",
               "Nothing runs side by side, and a change means reading everything again."),
    "sequential": ("Work where each step really needs the one before.",
                   "The slowest order, and every specialist runs even for a simple question."),
    "parallel": ("Broad work with separate parts and little time.",
                 "Specialists cannot use each other's results, so some work is repeated."),
}


@st.cache_data(ttl=20, show_spinner=False)
def compared() -> list[dict]:
    found = []
    for path in sorted(COMPARED.glob("*/report.json")):
        report = json.loads(path.read_text(encoding="utf-8"))
        if report["pattern"] not in APPROACHES or report["case"] not in CASES:
            continue
        state = {}
        if (path.parent / "state.db").exists():
            store = Store(path.parent / "state.db")
            state = store.get_value(f"plan:{report['case']}") or {}
            store.close()
        hard = strict_checks(NEEDS[report["case"]], report["answer"])
        found.append({**report, "state": state, "hard": hard, **tool_scores(report["case"], report["trace"])})
    return found


def compare_view() -> None:
    reports = compared()
    if not reports:
        st.caption("No saved comparison yet. Run: python -m evals.patterns_eval --folder=patterns_nvidia "
                   + " ".join(APPROACHES))
        return
    here = [c for c in CASES if any(r["case"] == c for r in reports)]
    case = st.segmented_control("Request", here, default=here[0], required=True, key="casebook-case",
                                format_func=CASES.get)
    rows = {r["pattern"]: r for r in reports if r["case"] == case}
    order = [a for a in APPROACHES if a in rows]
    st.caption(f"Same request, person, papers, model ({rows[order[0]]['model']}) and limits for each. "
               "One run each, so a small difference means little.")
    few, quick = min(order, key=lambda a: rows[a]["model_calls"]), min(order, key=lambda a: rows[a]["seconds"])

    def score(a):
        return rows[a]["checks_passed"] + sum(rows[a]["hard"].values())

    top = [APPROACHES[a][0] for a in order if score(a) == max(map(score, order))]
    level = len(top) == len(order) > 1
    st.markdown(f"**Most checks passed:** {'all level' if level else ' and '.join(top)}. **Fewest model calls:** {APPROACHES[few][0]} "
                f"({rows[few]['model_calls']}). **Fastest:** {APPROACHES[quick][0]} ({rows[quick]['seconds']:.0f} seconds).")
    harder = any(rows[a]["hard"] for a in order)
    st.table([{
        "Way of working": APPROACHES[a][0],
        "Task checks": f"{r['checks_passed']} of {r['checks']}",
        **({"Harder checks": f"{sum(r['hard'].values())} of {len(r['hard'])}"} if harder else {}),
        "Useful resources": f"{r['useful_chosen']} of {r['tools_chosen']} used",
        "Planning errors": "No plan" if r["planning_errors"] == "" else str(r["planning_errors"]),
        "Repeated work": r["repeated_tool_calls"], "Model calls": r["model_calls"],
        "Resource uses": r["tool_calls"], "Seconds": round(r["seconds"])} for a in order for r in [rows[a]]])
    for first in range(0, len(order), 2):
        for place, a in zip(st.columns(2, gap="large"), order[first:first + 2]):
            with place:
                st.markdown(f"#### {APPROACHES[a][0]}")
                st.markdown(f"**Good for:** {TRADE[a][0]}  \n**Cost:** {TRADE[a][1]}")
                draw(view(rows[a]["trace"], rows[a]["state"], a), key=f"compare-{case}-{a}", small=True)
                if missed := rows[a]["failed_checks"].split() + [k for k, ok in rows[a]["hard"].items() if not ok]:
                    st.caption("Did not pass: " + ", ".join(m.replace("_", " ") for m in missed))
                with st.expander("Read its answer"):
                    st.markdown(plain(rows[a]["answer"]))
