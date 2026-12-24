"""Start with: streamlit run app.py"""
import json
import threading
import time
import uuid

import streamlit as st
from streamlit.runtime.scriptrunner import add_script_run_ctx, get_script_run_ctx

from lcf import history
from lcf.config import DATA_ROOT, PROJECT_ROOT, Settings, allowed
from lcf.library import PROFILES, UNITS, Library, LibraryError
from lcf.llm import LLMError, make_client, make_quick_client
from lcf import memory
from lcf.investigate import STRATEGIES
from lcf.library import read_jsonl
from lcf.loop import run_with_memory
from lcf.proof import highlighted, locate
from evals.investigate_eval import OUT as RESEARCH, run_one
from evals.story_eval import OUT as WORKFLOWS
from evals.workflow_score import score
from ui.inbox import inbox_screen
from lcf.agents import team_for
from lcf.orchestrate import run_system, save_brief
from lcf.prompts import firm_system
from lcf.store import AREAS, Store
from lcf.story import load_actors, load_initial, make_actor
from lcf.tools import MATTER_TOOLS, ToolError, Tools
from evals.memory_eval import deliver
from evals.patterns_eval import HISTORY, table as pattern_table
from ui.research import benchmark_screen, investigation_screen

def plain(text: str) -> str:
    """Stop text written by a model from loading images or hiding links.

    A poisoned document could otherwise make the browser send data to a web address.
    """
    return text.replace("\\", "\\\\").replace("[", "\\[")


MEMORY = {"casefile": "Case file (facts, sources, lessons)", "recent": "Recent history only",
          "full": "Full history", "search": "Search past work",
          "summary": "Running summary"}
WAYS = {
    "orchestrator": ("Orchestrator and workers", "An orchestrator hands out tasks, reads each "
                     "report and decides who works next. Best when the work is hard to predict."),
    "sequential": ("Sequential", "Agents work one after another, each using the reports before "
                   "it. Best when every step depends on the last."),
    "parallel": ("Parallel", "Independent agents work at the same time. Best for speed."),
    "router": ("Router", "One decision sorts the request, then only the agents for that kind of "
               "request run. Best for keeping simple requests cheap."),
    "evaluator": ("Evaluator and optimizer", "A drafter writes, a reviewer checks it against the "
                  "sources, and the draft is revised until accepted. Best for quality."),
    "hierarchical": ("Hierarchical", "A manager briefs team leads, who run and sum up their own "
                     "agents. Best for large requests with separate parts."),
    "single": ("Single agent", "One agent with every tool. The baseline for comparison."),
}


def show_plan(events: list[dict]) -> None:
    """Which agents the orchestrator called, in what order, why, and what each reported."""
    plans = [e for e in events if e["type"] in ("plan", "delegated", "replanned")]
    if not plans:
        return
    finished = {e["step"]: e for e in events if e["type"] == "step_finished"}
    together = {s for e in events if e["type"] == "wave" and e["together"] for s in e["steps"]}
    postponed = {s for e in events if e["type"] == "postponed" for s in e["steps"]}
    steps = {s["id"]: s for p in plans for s in p["steps"]}
    st.subheader("Agents")
    leads = [e for e in events if e["type"] == "team_summary"]
    for number, plan in enumerate(plans, 1):
        called = ", ".join(s["agent"] for s in plan["steps"]) or "no one else"
        news = " after new information" if plan["type"] == "replanned" else ""
        st.text(f"Round {number}{news}: called {called}. {plan['reason']}")
    st.dataframe([{
        "Step": i, "Agent": s["agent"], "Task": s["goal"], "Tools": ", ".join(s["tools"]),
        "After": ", ".join(s["depends_on"]),
        "Ran": "with others" if i in together else "alone" if i in finished else "",
        "Status": finished[i]["status"] if i in finished
        else "postponed" if i in postponed else "dropped",
    } for i, s in steps.items()], hide_index=True)
    for name, event in finished.items():
        with st.expander(f"Report from {name}"):
            if event.get("verdict"):
                st.caption(f"Verdict: {event['verdict']}")
            st.text(event["findings"])
    for lead in leads:
        with st.expander(f"Summary from the {lead['team'].replace('_', ' ')} lead"):
            st.text(lead["findings"])


st.set_page_config(page_title="Living Case File", layout="wide")
STATE = PROJECT_ROOT / "results/ui/state.db"


@st.cache_resource
def library() -> Library:
    return Library(DATA_ROOT)


def open_store() -> Store:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    store = Store(STATE)
    if not store.get_value("ready"):
        load_initial(store, DATA_ROOT)
        store.set_value("ready", True)
    return store


people = load_actors(DATA_ROOT)
with st.sidebar:
    st.title("Living Case File")
    person = people[st.selectbox("You are", list(people), format_func=lambda p: people[p]["name"])]
    st.caption(person["role"])
    st.caption(f"Model: {Settings.from_env().model}")
    st.caption("Can read: " + ", ".join(v.replace("_", " ") for v in person["allowed_visibility"])
               + f" (matter {', '.join(person['allowed_matters'])})")
    st.caption("Can approve actions" if person["may_approve_story_sandbox_actions"]
               else "Cannot approve actions")
    if st.button("Reset the matter", disabled=not person["may_approve_story_sandbox_actions"]):
        fresh = open_store()
        fresh.wipe()
        fresh.close()
        st.session_state.clear()
        st.rerun()

actor = make_actor(person)
store = open_store()
ask, autonomous, inbox, comparison, investigation, story, documents, workspace, court = st.tabs(
    ["Ask", "Autonomous investigation", "Matter inbox", "Benchmark", "Earlier research runs",
     "Story runs", "Documents", "Workspace", "Court library"])


def source_text(folder, document_id: str) -> str | None:
    """A judgment, or a matter document this person may read, as that run saw it."""
    if document_id in library().judgments:
        return library().judgments[document_id]["text"]
    saved = Store(folder / "state.db")
    doc = saved.document(document_id)
    saved.close()
    return doc["text"] if doc and actor.can_read(doc) else None


def show_report(folder) -> None:
    data = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    report, claims = data["report"], data["report"].get("claims", [])
    if data["error"]:
        st.error(data["error"])
    verified = sum(c["check"] == "verified" for c in claims)
    st.caption(f"{verified} of {len(claims)} claims verified | {data['model_calls']} model calls | "
               f"{data['seconds']} seconds | {data['model']}")
    st.subheader("Conclusion")
    st.text(report.get("conclusion") or "No conclusion was reached.")
    st.subheader("Proof view")
    st.caption("Verified means the quoted words are in that source and it was opened. It does "
               "not mean the claim follows from them: read the passage.")
    for number, claim in enumerate(claims, 1):
        mark = "✅" if claim["check"] == "verified" else "⚠️"
        with st.expander(f"{mark} {number}. {claim['check']}: {claim['kind'].replace('_', ' ')}"):
            st.text(claim["claim"])
            document_id = str(claim.get("document_id", "")).split(":")[0]
            text = source_text(folder, document_id)
            parts = locate(text, str(claim.get("quote", ""))) if text else None
            st.caption(document_id)
            if parts:
                st.html(highlighted(parts))
            else:
                st.text(f"Offered quotation, not found in the source: {claim.get('quote')}")
    if data["objections"]:
        st.subheader("Opposing counsel")
        for objection in data["objections"]:
            st.text(f"Claim {objection.get('claim_number')}: {objection.get('problem')}")
        st.caption("The findings were revised after these objections." if data["reopened"]
                   else "The findings were not revised.")
    for title, key in (("The other side's best reading", "competing_view"),
                       ("Cannot be established", "cannot_establish"), ("Next steps", "next_steps")):
        if value := report.get(key):
            st.subheader(title)
            st.text("\n".join(f"- {v}" for v in value) if isinstance(value, list) else value)

with ask:
    if actor.can_see_actions(actor.org, "A") and st.button("Use Nisha's request: prepare matter A for review"):
        st.session_state["goal"] = next(
            r["text"] for r in read_jsonl(DATA_ROOT / "story/requests.jsonl")
            if r["request_id"] == "S01")
    goal = st.text_area("What do you need?", key="goal",
                        placeholder="Compare both sides' accounts of the payment.")
    way = st.selectbox("How the agents work together", list(WAYS), format_func=lambda w: WAYS[w][0])
    st.caption(WAYS[way][1])
    keep = st.checkbox("Save the answer as the preliminary brief", disabled=not
                       actor.can_see_actions(actor.org, actor.allowed_matters[0]))
    with st.expander("Who can do what"):
        st.table([{"Person": p["name"], "Role": p["role"], "Matter": ", ".join(p["allowed_matters"]),
                   "Can read": ", ".join(v.replace("_", " ") for v in p["allowed_visibility"]),
                   "Approves": "yes" if p["may_approve_story_sandbox_actions"] else "no",
                   "Carries out approved actions":
                       "yes" if p["may_execute_approved_story_actions"] else "no"}
                  for p in people.values()])
        mine = team_for(actor, [*MATTER_TOOLS, "read_artifacts", "write_artifact",
                                "search_judgments", "read_judgment", "read_unit"])
        st.caption(f"Agents that can work for {person['name']}")
        st.table([{"Agent": n.replace("_", " "), "Job": a["job"], "Tools": ", ".join(a["tools"])}
                  for n, a in mine.items()])
    recall = st.selectbox("Memory of earlier work", list(MEMORY), format_func=MEMORY.get)
    with st.expander("New information arriving while it works (only the orchestrator replans)"):
        news = st.text_area("Text of a new client email",
                            placeholder="Our bank now says the payment reached us on 2 April.")
    if st.button("Run", type="primary", disabled=not goal.strip()):
        try:
            client = make_client(Settings.from_env())
        except LLMError as error:
            st.error(str(error))
        else:
            # Limits are per request, so count from what this matter has already used.
            used = store.usage()
            store.set_value("result", None)
            store.set_value("actor", actor.to_dict())
            tools = Tools(store, actor, available=MATTER_TOOLS, library=library(),
                          matter=actor.allowed_matters[0], max_calls=used["tool_calls"] + 40)
            matter = actor.allowed_matters[0]
            tools.names = memory.tools_for(recall, tools.names)
            first = len(store.trace())
            arrival = None
            if news.strip() and way != "single":
                def arrival(target, text=news.strip(), matter=actor.allowed_matters[0]):
                    document_id = f"new-email-{uuid.uuid4().hex[:6]}"
                    target.add_document(doc_id=document_id, text=text, org=actor.org,
                                        matter=matter, visibility="matter_shared",
                                        kind="client_email")
                    target.notify(f"A new document has arrived: {document_id} (client email).")
            started = time.time()
            with st.status("Working", expanded=True) as status:
                page = get_script_run_ctx()

                def progress(text):
                    # LangChain runs tools on its own threads, which Streamlit must be told about.
                    add_script_run_ctx(threading.current_thread(), page)
                    st.text(f"{time.time() - started:.0f}s: {text}")

                def work(whole_goal):
                    return run_system(way, store, tools, client, run_id=str(uuid.uuid4()),
                                      goal=whole_goal, arrival=arrival,
                                      quick_client=make_quick_client(Settings.from_env()),
                                      max_model_calls=used["model_calls"] + 30,
                                      deadline=started + allowed(420),
                                      system_prompt=firm_system(person["name"], person["role"]),
                                      on_step=progress)

                turn = run_with_memory(store, actor, matter, goal, recall, work, client,
                                       team=way != "single", on_step=progress)
                result, earlier, used_memory = turn["result"], turn["block"], turn["stats"]
                spent = {k: (v or 0) - (used[k] or 0) for k, v in store.usage().items()}
                if matter == "A":
                    history.add(HISTORY, [{
                        **spent, "source": "app", "case": "asked on screen", "pattern": way,
                        "model": client.model, "person": actor.actor_id,
                        "outcome": result["outcome"], "seconds": round(time.time() - started, 1),
                        "agents": " ".join(e["agent"] for e in store.trace()[first:]
                                           if e["type"] == "step_finished")}])
                if keep and result["outcome"] != "failed":
                    try:
                        save_brief(tools, result, store.trace()[first:])
                    except ToolError as error:
                        st.error(str(error))
                status.update(label=f"Finished in {time.time() - started:.0f} seconds",
                              expanded=False)
            # Kept per person, so switching person never shows someone else's answer.
            st.session_state[f"last-{actor.actor_id}"] = (result, store.trace()[first:])
            st.session_state[f"memory-{actor.actor_id}"] = (earlier, used_memory)
    if last := st.session_state.get(f"last-{actor.actor_id}"):
        result, steps = last
        if given := st.session_state.get(f"memory-{actor.actor_id}"):
            with st.expander(f"Memory given: {given[1]['items']} items, "
                             f"{given[1]['characters']} characters"):
                st.text(given[0] or "Nothing from earlier work.")
        show_plan(steps)
        st.subheader(result["outcome"].replace("_", " ").capitalize())
        st.markdown(plain(result["answer"]))
        if result["evidence_ids"]:
            st.caption("Sources: " + ", ".join(result["evidence_ids"]))
        with st.expander(f"Trace ({len(steps)} steps)"):
            st.json(steps, expanded=False)
    if actor.can_see_actions(actor.org, "A") and (compared := pattern_table()):
        with st.expander("Pattern comparison (saved runs of python -m evals.patterns_eval)"):
            st.dataframe(compared, hide_index=True)
    if actor.can_see_actions(actor.org, "A") and (runs := history.read(HISTORY)):
        with st.expander(f"Every run so far ({len(runs)})"):
            st.dataframe(runs[::-1], hide_index=True)

with autonomous:
    if "team_internal" in actor.allowed_visibility:
        investigation_screen(actor)
    else:
        st.caption("Only the firm's team can run investigations here.")

with inbox:
    if actor.can_see_actions(actor.org, "A"):
        inbox_screen(store, actor, {k: v["name"] for k, v in people.items()},
                     "2026-04-09T10:00:00+05:30")
    else:
        st.caption("Only the matter A team can see the inbox.")

with comparison:
    if actor.can_see_actions(actor.org, "A"):
        benchmark_screen(actor)
    else:
        st.caption("Only the matter A team can see the comparison.")

with investigation:
    # The research questions belong to matter A's team, so others see nothing here.
    if not actor.can_see_actions(actor.org, "A"):
        st.caption("Only the matter A team can see this research.")
    else:
        questions = {q["question_id"]: q
                     for q in read_jsonl(DATA_ROOT / "research/questions.jsonl")}
        chosen = st.selectbox("Question", list(questions),
                              format_func=lambda q: f"{q}: {questions[q]['question'][:90]}...")
        left, right = st.columns(2)
        strategy = left.selectbox("Strategy", STRATEGIES, index=len(STRATEGIES) - 1,
                                  format_func=lambda s: s.replace("_", " "))
        profile = right.selectbox("Retrieval profile", PROFILES)
        folder = RESEARCH / f"{chosen}-{strategy}-{profile}"
        if st.button("Investigate (uses model requests)"):
            with st.spinner("Investigating"):
                run_one(strategy, questions[chosen], profile, library())
        if (folder / "report.json").exists():
            show_report(folder)
        else:
            st.caption("No saved run for this choice yet.")

with story:
    # These runs contain the whole matter A story, including internal work.
    saved = sorted(WORKFLOWS.glob("*/report.json"))
    if not actor.can_see_actions(actor.org, "A") or "lawyer_private" not in actor.allowed_visibility:
        st.caption("Only a matter A lawyer with full access can see these runs.")
    elif not saved:
        st.caption("No runs yet. In a terminal: python -m evals.story_eval")
    else:
        reports = {p.parent.name: json.loads(p.read_text(encoding="utf-8")) for p in saved}
        reports = {k: r for k, r in reports.items() if "reviews" in r}
        rows = []
        for name, report in reports.items():
            case = "noisy_week" if name.startswith("noisy_week") else "story"
            values = {**report["measures"], **score(report, case)}
            rows.append({"run": name, "finished": report["completed"], **{
                k: str(values[k]) for k in (
                    "recall_in_window", "precision", "unnecessary", "missed_changes",
                    "duplicate_effects", "leaks", "model_calls", "seconds")}})
        st.subheader("Comparison")
        st.table(rows)
        if reports:
            picked = st.selectbox("Timeline of one run", list(reports))
            if reports[picked]["stopped"]:
                st.warning(reports[picked]["stopped"])
            for review in reports[picked]["reviews"]:
                made = ", ".join(d["type"] for d in review.get("decisions", []))
                st.text(f"Review {review['at']}: {'made' if review['reviewed'] else 'skipped'}, "
                        f"{review['model_calls']} model calls. {made}")
            for turn in reports[picked]["turns"]:
                with st.expander(f"{turn['turn']} | {turn['actor']} | {turn['outcome']} | "
                                 f"{turn['model_calls']} model calls"):
                    st.text(turn["answer"])
                    if turn["changed"]:
                        st.text("Changed: " + ", ".join(turn["changed"]))

with documents:
    if (person["allowed_matters"][0] == "A" and not store.document("matter-a-response", "v2")
            and st.button("A corrected reply arrives from Horizon")):
        deliver(store, [("matter-a-response", "v2")])
        st.rerun()
    for doc in store.documents(actor):
        replaced = store.superseded_by(doc, actor)
        label = f"{doc['doc_id']} {doc['version']}" + (f" (replaced by {replaced})" if replaced else "")
        with st.expander(label):
            st.text(doc["text"])

with workspace:
    st.subheader("Needs rechecking")
    changed = memory.ripple(store, actor)
    if changed:
        st.warning("These rest on a document that has since changed.")
        st.dataframe(changed, hide_index=True)
    else:
        st.caption("Nothing rests on an outdated document.")
    if actor.can_see_actions(actor.org, actor.allowed_matters[0]):
        with st.expander("Save a fact yourself"):
            current = [d["doc_id"] for d in store.documents(actor) if not store.superseded_by(d)]
            name = st.text_input("Name", placeholder="payment_date")
            value = st.text_input("Value", placeholder="28 March 2026")
            source = st.selectbox("Proved by", current)
            if st.button("Save fact", disabled=not (name and value)):
                memory.allow_again(store, actor.allowed_matters[0], value)
                store.set_value("private_context", False)
                writer = Tools(store, actor, available=MATTER_TOOLS, matter=actor.allowed_matters[0],
                               max_calls=store.usage()["tool_calls"] + 1)
                saved = writer.call("write_memory",
                                    {"key": name, "value": value, "source_id": source})
                st.session_state["saved-note"] = saved.get("error") or (
                    f"Saved {name} = {value}, proved by {source}. See the Memory table below.")
                st.rerun()
        if note := st.session_state.pop("saved-note", None):
            st.info(note)
    facts = list(store.records("memory", actor))
    if facts and actor.can_see_actions(actor.org, actor.allowed_matters[0]):
        with st.expander("Delete a saved fact"):
            chosen = st.selectbox("Fact", facts)
            if st.button("Delete it"):
                memory.delete(store, actor, chosen)
                st.rerun()
    if actor.can_see_actions(actor.org, actor.allowed_matters[0]):
        with st.expander("Forget something everywhere"):
            st.caption("Removes it from saved facts, earlier answers and summaries. The audit "
                       "trace is kept. An agent cannot save it again.")
            unwanted = st.text_input("Value to forget", placeholder="28 March 2026")
            if st.button("Forget it", disabled=len(unwanted.strip()) < 4):
                gone = memory.forget(store, actor, actor.allowed_matters[0], unwanted)
                st.session_state["forgotten-note"] = (
                    f"Removed {gone['facts']} facts and {gone['lines']} lines of earlier work."
                    + (f" Check these work products by hand: {', '.join(gone['check'])}."
                       if gone["check"] else ""))
                st.rerun()
        if note := st.session_state.pop("forgotten-note", None):
            st.info(note)
    st.subheader("Lessons learned")
    if learned := memory.lessons(store):
        st.dataframe([{"Rule": i["rule"], "Agent": i["agent"].replace("_", " ") or "any",
                       "Mistake seen": i["seen"], "Given and avoided": i["helped"],
                       "Given and repeated": i["hurt"],
                       "Status": "retired" if memory.retired(i) else "in use"}
                      for i in learned.values()], hide_index=True)
    else:
        st.caption("None yet. They come from mistakes in earlier runs and hold no case facts.")
    st.subheader("Proposed actions")
    if note := st.session_state.pop("approval-note", None):
        st.info(note)
    proposals = store.proposals(actor)
    if not proposals:
        st.caption("Nothing proposed yet.")
    done = {entry["action_id"] for entry in store.ledger()}
    for proposal in proposals:
        number = proposal["proposal_id"]
        with st.container(border=True):
            st.write(f"**{proposal['operation'].replace('_', ' ').capitalize()}**")
            st.json(proposal["payload"])
            st.caption("Based on: " + (", ".join(proposal["sources"]) or "no document"))
            if f"proposal-{number}" in done:
                st.success("Approved and done")
            elif proposal["status"] != "needs_approval":
                st.caption(f"This proposal was {proposal['status']}.")
            elif not actor.can_approve:
                st.caption("Waiting for someone who is allowed to approve.")
            elif st.button("Approve", key=f"approve-{number}"):
                approver = Tools(store, actor, available=MATTER_TOOLS, max_calls=0,
                                 matter=actor.allowed_matters[0])
                outcome = approver.approve(number)
                st.session_state["approval-note"] = outcome.get("reason") or (
                    "Approved and done." if outcome["status"] in ("done", "already_done")
                    else "Approved. Someone allowed to act must carry it out.")
                st.rerun()
    for area in AREAS:
        records = store.records(area, actor)
        st.subheader(area.capitalize())
        if records:
            st.dataframe([{"ID": k, "Value": str(r["value"]), "Sources": ", ".join(map(str, r["sources"])),
                           "Visibility": r["visibility"]} for k, r in records.items()],
                         hide_index=True)
        else:
            st.caption("Nothing you can see here yet.")

with court:
    query = st.text_input("Search 230 judgments", placeholder="no-dues certificate signed under pressure")
    left, right = st.columns(2)
    profile = left.selectbox("Index", PROFILES)
    method = right.selectbox("Method", ("words", "meaning"))
    if query:
        try:
            hits = library().search(query, profile, method)
        except LibraryError as error:
            st.error(str(error))
            hits = []
        for hit in hits:
            with st.expander(f"{hit['title']} ({hit['decision_date']})"):
                st.text(hit["text"])
                st.caption(f"{hit['document_id']} | {hit['source_version']} "
                           f"{hit['start']}-{hit['end']} | score {hit['score']}")
                unit = st.selectbox("Saved analysis", ("None", *UNITS), key=hit["document_id"])
                if unit != "None":
                    st.json(library().unit(unit, hit["document_id"])["data"], expanded=False)

store.close()
