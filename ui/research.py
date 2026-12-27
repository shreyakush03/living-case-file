"""The Autonomous Investigation and Benchmark screens. They only show what the engine saved."""
from __future__ import annotations

import uuid

import altair as alt
import pandas as pd
import streamlit as st

from evals import research_benchmark as benchmark
from lcf.config import DATA_ROOT, Settings, model_folder
from lcf.library import read_jsonl

from . import client
from .results import ink

STRATEGIES = {
    "auto": "Let the investigator decide",
    "challenger": "Investigator and challenger",
    "react": "Iterative (decides each next step)",
    "plan_execute": "Plan, then investigate each issue",
    "retrieve_verify": "Search once, answer, verify (baseline)",
}
ROUTES = {
    "record": "It decided the matter documents answer this, and checked that answer.",
    "research": "It decided this needs research in the judgments, one step at a time.",
    "contested": "It decided this is disputed, so a second agent challenges the findings.",
    "outside": "It decided this is not about the matter or the supplied judgments."}
PROFILES = {"plain": "Plain text", "metadata": "Enriched with metadata"}
STATUS = {"supported": ("Verified", "green"), "contradicted": ("Contradicted", "red"),
          "unsupported": ("Not supported", "orange"), "unresolved": ("Unresolved", "gray")}
RUN = {"queued": "Waiting to start", "running": "Investigating",
       "paused": "Paused: quota or network. It can carry on from here",
       "needs_review": "Waiting for a lawyer's answer", "finished": "Finished",
       "failed": "Failed", "stopped": "Stopped"}
BUSY = ("queued", "running")
START_API = (r".\.venv\Scripts\python.exe -X utf8 -m uvicorn api.main:app "
             "--host 127.0.0.1 --port 8000")


def safe(text) -> str:
    """Model and document text must not load images, hide links or turn into formatting."""
    text = str(text or "")
    for mark in "\\[]*_`#<>$|~:":
        text = text.replace(mark, "\\" + mark)
    return text


def bullets(title: str, items) -> None:
    if items:
        st.markdown(f"**{title}**")
        st.markdown("\n".join(f"- {safe(i)}" for i in items))


def show_claim(claim: dict) -> None:
    label, colour = STATUS.get(claim.get("status"), ("Not checked yet", "gray"))
    st.markdown(f":{colour}[**{label}**] {safe(claim.get('claim'))}")
    with st.expander("Source and check"):
        st.caption(f"{claim.get('document_id') or 'No source'} "
                   f"{claim.get('source_version') or ''}")
        st.text(f"“{claim.get('quote', '')}”")
        if claim.get("reason"):
            st.text(f"Check: {claim['reason']}")
        if claim.get("checks"):
            st.caption("Passed: " + ", ".join(claim["checks"]))
        if other := claim.get("contrary"):
            st.text(f"Against it, {other.get('title')}: “{other.get('quote')}”")


def show_debate(work: dict) -> None:
    """The investigator's findings, the challenges to them, and what changed."""
    st.subheader("Investigator and challenger")
    rounds = work.get("previous_findings") or []
    for number, earlier in enumerate(rounds, 1):
        with st.expander(f"Findings, round {number} (later revised)"):
            st.text(earlier.get("conclusion", ""))
            for claim in earlier.get("claims", []):
                show_claim(claim)
    if current := (work.get("findings") or {}).get("conclusion"):
        st.markdown(f"**{'Revised' if rounds else 'First'} position**")
        st.text(current)
    challenges = [h for h in work.get("history") or [] if h["action"] == "challenged"]
    st.markdown(f"**Challenges** (reviewed {len(challenges)} "
                f"time{'s' if len(challenges) != 1 else ''})")
    for item in work.get("objections") or []:
        st.text(f"• {item.get('problem', '')}")
        if item.get("quote"):
            found = "quotation found" if item.get("quote_found") else "quotation NOT found"
            st.caption(f"{found}: “{safe(item['quote'])}”")
    if challenges and not work.get("objections"):
        st.caption("The last review raised no objection.")


def show_workings(work: dict) -> None:
    left, right = st.columns(2)
    with left:
        st.subheader("Issues")
        for issue in work.get("issues") or []:
            st.markdown(f"- *{issue['type'].capitalize()}*: {safe(issue['text'])}")
        if not work.get("issues"):
            st.caption("This strategy lists none, or it has not got there yet.")
    with right:
        st.subheader("Plan")
        for item in work.get("plan") or []:
            st.markdown(f"- {safe(item.get('query'))} (in {safe(item.get('resource'))}): "
                        f"{safe(item.get('why'))}")
        if not work.get("plan"):
            st.caption("This strategy makes none, or it has not got there yet.")
    evidence = work.get("evidence") or []
    st.subheader(f"Evidence opened ({len(evidence)})")
    for item in evidence:
        with st.expander(f"{safe(item.get('title') or item['document_id'])} "
                         f"({item['source_version']}, characters {item['start']}"
                         f"–{item['end']})"):
            if item.get("found_by"):
                st.caption(f"Found by: {safe(item['found_by'])}")
            st.text(item["text"])


def show_trace(history: list) -> None:
    with st.expander(f"Investigation trace ({len(history)} steps)"):
        st.dataframe([{
            "Step": n, "Action": h["action"], "Why": h["why"], "Resource": h.get("resource"),
            "Found": str(h.get("found", "")), "Claim or issue": h.get("claim") or h.get("issue"),
            "Contradiction": "yes" if h.get("contradiction") else "",
            "What changed": h.get("change"), "Next": h.get("next"),
            "Model calls so far": (h.get("usage_so_far") or {}).get("model_calls"),
            "Input tokens so far": (h.get("usage_so_far") or {}).get("input_tokens"),
        } for n, h in enumerate(history, 1)], hide_index=True)


def show_report(result: dict) -> None:
    report = result["report"]
    st.subheader("Conclusion")
    st.text(report.get("conclusion", ""))
    st.caption(f"Stopped because: {report.get('stop_reason', '')}")
    if changes := (result.get("changes") or {}).get("findings"):
        st.subheader("What the new evidence changed")
        st.dataframe([{"Outcome": c["outcome"], "Before": c["before"], "After": c["after"],
                       "What changed": c["what_changed"], "Because of": c["because_of"]}
                      for c in changes], hide_index=True)
    st.subheader("Claims")
    for claim in result["claims"]:
        show_claim(claim)
    if not result["claims"]:
        st.caption("No claim was put forward.")
    left, right = st.columns(2)
    with left:
        bullets("Established facts", report.get("established_facts"))
        bullets("Legal interpretations", report.get("legal_interpretations"))
        bullets("Competing interpretations", report.get("competing_interpretations"))
        bullets("Assumptions", report.get("assumptions"))
    with right:
        bullets("What the evidence cannot establish", report.get("cannot_establish"))
        bullets("Open questions", report.get("open_questions"))
        bullets("Missing facts", report.get("missing_facts"))
        bullets("Not available", report.get("unavailable"))
    bullets("Recommended next steps", report.get("next_steps"))
    usage = result.get("usage") or {}
    st.caption(f"{usage.get('model_calls')} model calls, {usage.get('input_tokens')} input and "
               f"{usage.get('output_tokens')} output tokens")


def show_run(run_id: str, actor_id: str) -> None:
    status = client.call("GET", f"/investigations/{run_id}", actor_id=actor_id)
    st.info(RUN.get(status["status"], status["status"]))
    if (status["error"] or "").startswith("HTTP 429"):
        st.warning("Gemini's free requests have run out. The daily limit resets at about 1:30 PM "
                   "India time. What was done so far is saved: press Carry on after that. "
                   "To work without a limit, use a model on this computer:")
        st.code(".\\.venv\\Scripts\\python.exe -X utf8 free_model.py local", language="powershell")
    elif status["error"]:
        st.caption(safe(status["error"]))
    if status["status"] in BUSY and status["progress"]:
        st.text("\n".join(status["progress"][-6:]))
    if status["status"] in (*BUSY, "paused", "needs_review") and st.button(
            "Stop", key=f"stop-{run_id}", help="Ends it for good, after the current request"):
        client.call("POST", f"/investigations/{run_id}/stop", {"actor_id": actor_id})
        st.rerun()
    if status["status"] == "paused" and st.button("Carry on", key=f"resume-{run_id}"):
        client.call("POST", f"/investigations/{run_id}/resume", {"actor_id": actor_id})
        st.rerun()
    if status["status"] == "needs_review":
        waiting = next((r for r in client.call("GET", "/reviews", actor_id=actor_id)["reviews"]
                        if r["investigation_id"] == run_id), {})
        st.text(waiting.get("question") or "")
        for claim in waiting.get("claims", []):
            st.text(f"• {claim}")
        with st.form(f"answer-{run_id}"):
            answer = st.text_area("Your answer (recorded as your statement, not as proof)")
            if st.form_submit_button("Send and carry on") and answer.strip():
                client.call("POST", f"/investigations/{run_id}/resume",
                            {"actor_id": actor_id, "answer": answer.strip()})
                st.rerun()
    work = client.call("GET", f"/investigations/{run_id}/workings", actor_id=actor_id)
    if work.get("route"):
        st.caption(ROUTES[work["route"]])
    if status["status"] == "finished":
        show_report(client.call("GET", f"/investigations/{run_id}/result", actor_id=actor_id))
    if any(h["action"] == "challenged" for h in work.get("history") or []):
        show_debate(work)
    if work.get("history"):
        show_workings(work)
        show_trace(work["history"])


def engine_missing() -> bool:
    if client.engine_running():
        return False
    st.warning("The investigation engine is not running. Start it in PowerShell, in the "
               "project folder:")
    st.code(START_API, language="powershell")
    return True


def new_investigation(actor) -> None:
    questions = {q["question_id"]: q["question"]
                 for q in read_jsonl(DATA_ROOT / "research/questions.jsonl")
                 if q["matter"] in actor.allowed_matters}
    chosen = st.selectbox("What to investigate", ["own", *questions], key="ai-question",
                          format_func=lambda q: "My own question" if q == "own"
                          else f"{q}: {questions[q][:110]}")
    own = ""
    if chosen == "own":
        own = st.text_area("Your question", key="ai-own",
                           placeholder="Who is leading this matter? What do the two sides "
                                       "disagree about?")
        st.caption("It decides how much work the question needs. It can only use this matter's "
                   "documents and the supplied judgments.")
    else:
        st.caption(safe(questions[chosen]))
    with st.expander("Choose the way of working yourself"):
        left, right = st.columns(2)
        strategy = left.selectbox("Strategy", STRATEGIES, format_func=STRATEGIES.get, key="ai-way")
        profile = right.selectbox("Search text", PROFILES, format_func=PROFILES.get,
                                  key="ai-profile")
        one, two, three = st.columns(3)
        budget = {"model_calls": one.number_input("Most model calls", 1, 60, 30),
                  "searches": two.number_input("Most searches", 1, 40, 20),
                  "rounds": three.number_input("Most rounds of re-investigation", 0, 3, 2)}
    st.caption(f"Matter {actor.allowed_matters[0]}, as {actor.actor_id.capitalize()}, "
               f"using {client.engine_model()}")
    remember = st.checkbox("Save the verified findings to the matter file", value=False)
    review = st.checkbox("Ask a lawyer when a contradiction cannot be settled", value=False)
    n8n = client.n8n_running()
    st.caption("n8n is running and will start this." if n8n
               else "n8n is not running, so the engine will start this directly.")
    if st.button("Start the investigation", type="primary",
                 disabled=chosen == "own" and len(own.strip()) < 10):
        body = {"actor_id": actor.actor_id, "strategy": strategy, "profile": profile,
                "budget": budget, "remember": remember, "human_review": review,
                "request_key": f"app-{uuid.uuid4().hex}",
                **({"question": own.strip()} if chosen == "own" else {"question_id": chosen})}
        with st.spinner("Starting"):
            run_id, how = client.start(body, n8n)
        st.session_state[f"ai-run-{actor.actor_id}"] = run_id
        st.toast(f"Started {how}")


def evidence_and_findings(actor) -> None:
    matter = actor.allowed_matters[0]
    with st.form("ai-evidence", clear_on_submit=True):
        st.markdown("**New evidence**")
        name = st.text_input("Short name (small letters and dashes; use the same name for a "
                             "corrected version)", placeholder="letter-from-client")
        text = st.text_area("Text of the document")
        if st.form_submit_button("Add it to the matter"):
            taken = client.call("POST", f"/matters/{matter}/evidence", {
                "actor_id": actor.actor_id,
                "documents": [{"document_id": name.strip(), "text": text.strip()}]})
            for row in taken["results"]:
                st.success(f"{row['document']}: {row['result']}")
            if taken["intake_id"] and not client.n8n_running():
                client.call("POST", f"/evidence/{taken['intake_id']}/review")
                st.caption("n8n is not running, so the engine started the recheck directly.")
    saved = client.call("GET", f"/matters/{matter}/findings", actor_id=actor.actor_id)["findings"]
    st.markdown(f"**Saved findings ({len(saved)})**")
    if not saved:
        st.caption("None yet. Tick “Save the verified findings” when you start an "
                   "investigation.")
    for finding in saved:
        with st.expander(f"{finding.get('state')}: {safe(finding['claim'])[:140]}"):
            st.text(f"Now: {finding['claim']}")
            if finding.get("what_changed"):
                st.text(f"Changed: {finding['what_changed']} (because of "
                        f"{finding['because_of']})")
            for old in reversed(finding["earlier"]):
                st.text(f"Until {old['replaced']}: {old['claim']}")


def investigation_screen(actor) -> None:
    if engine_missing():
        return
    try:
        with st.expander("New investigation", expanded=f"ai-run-{actor.actor_id}"
                         not in st.session_state):
            new_investigation(actor)
        with st.expander("New evidence and saved findings"):
            evidence_and_findings(actor)
        runs = {r["investigation_id"]: r for r in client.call(
            "GET", "/investigations", actor_id=actor.actor_id)["investigations"]}
        if not runs:
            st.caption("No investigations yet.")
            return
        latest = st.session_state.get(f"ai-run-{actor.actor_id}")
        names = list(runs)
        chosen = st.selectbox(
            "Show", names, index=names.index(latest) if latest in names else 0,
            format_func=lambda i: f"{runs[i]['created'][:16].replace('T', ' ')} UTC, "
                                  f"{runs[i]['kind'].replace('_', ' ')}, {runs[i]['status']}: "
                                  f"{runs[i]['question'][:80]}")
        # Refresh only this part, and only while something is happening.
        busy = runs[chosen]["status"] in BUSY

        @st.fragment(run_every=3 if busy else None)
        def live():
            try:
                show_run(chosen, actor.actor_id)
                now = client.call("GET", f"/investigations/{chosen}", actor_id=actor.actor_id)
            except client.EngineError as error:
                st.error(str(error))
                return
            if busy and now["status"] not in BUSY:
                st.rerun()

        live()
    except client.EngineError as error:
        st.error(str(error))


# --- the comparison -----------------------------------------------------------------
CHARTS = {  # measure: (title, what is good, is it a share from 0 to 1)
    "issue_coverage": ("Issues covered", "higher is better", True),
    "evidence_coverage": ("Required evidence used", "higher is better", True),
    "claim_support": ("Claims that passed the check", "higher is better", True),
    "false_acceptance": ("Unsupported claims accepted", "lower is better", True),
    "false_rejection": ("Supported claims missed", "lower is better", True),
    "resource_precision": ("Opened judgments that mattered", "higher is better", True),
    "model_calls": ("Model calls", "lower is cheaper", False),
    "total_tokens": ("Tokens", "lower is cheaper", False),
    "seconds": ("Seconds", "lower is faster", False),
}
SHORT = {"retrieve_verify": "Search once", "plan_execute": "Plan and execute",
         "react": "Iterative", "challenger": "Challenger"}


def bar(rows: list[dict], measure: str, colour: str):
    title, note, share = CHARTS[measure]
    data = pd.DataFrame([{"Strategy": SHORT[r["strategy"]], "value": r[measure],
                          "Runs": r["runs"]} for r in rows if r.get(measure) is not None])
    if data.empty:
        return None
    form = ".0%" if share else ",.0f"
    base = alt.Chart(data).encode(
        y=alt.Y("Strategy:N", sort=list(SHORT.values()), title=None,
                axis=alt.Axis(ticks=False, domain=False, labelLimit=140,
                              labelOverlap=False)),
        x=alt.X("value:Q", title=None, axis=None,
                scale=alt.Scale(domain=[0, 1.18 if share else float(data["value"].max()) * 1.25
                                        or 1])),
        tooltip=[alt.Tooltip("Strategy:N"), alt.Tooltip("value:Q", title=title, format=form),
                 alt.Tooltip("Runs:Q", title="Runs averaged")])
    bars = base.mark_bar(size=14, cornerRadiusEnd=4, color=colour)
    labels = base.mark_text(align="left", dx=5, color=ink()).encode(text=alt.Text("value:Q", format=form))
    return (bars + labels).properties(height=alt.Step(26), title=alt.Title(title, subtitle=note, subtitleColor=ink()))


def benchmark_screen(actor) -> None:
    # The saved runs may come from another model than the one the app is using now.
    saved = sorted(p.name for p in benchmark.OUT.glob("*") if p.is_dir())
    current = Settings.from_env().model
    model = current if not saved or model_folder(current) in saved else saved[0]
    if len(saved) > 1:
        model = st.selectbox("Model", saved, key="benchmark-model", index=saved.index(
            model_folder(current)) if model_folder(current) in saved else 0)
    summary = benchmark.summarise(model)
    st.caption("Every number comes from a saved run, scored after it ended. The reference has "
               "3 checked claims per question and each setup runs once, so small differences "
               "mean little.")
    st.markdown(f"**{summary['finished']} of {summary['expected']} runs scored** with "
                f"{safe(model)}")
    if client.engine_running():
        try:
            state = client.call("GET", "/benchmarks/runs/all")
        except client.EngineError:
            state = {}
        if state.get("status") in BUSY:
            st.info(f"Running: {state.get('now', 'about to start')}")
            st.button("Refresh")
        elif summary["missing"] and model_folder(model) == model_folder(current):
            if state.get("status") == "paused":
                st.warning(f"Stopped at {state['now']}, probably by the daily quota. Start again "
                           "after 1:30 PM and it carries on.")
            if st.button(f"Run the {len(summary['missing'])} missing runs"):
                client.call("POST", "/benchmarks/all")
                st.rerun()
            st.caption("This uses many Gemini requests. Don't start it while the same benchmark "
                       "is running in PowerShell or n8n.")
    rows = summary["strategies"]
    if not rows:
        st.caption("No scored runs yet.")
        return
    if len({r["runs"] for r in rows}) > 1 or len(rows) < len(SHORT):
        st.warning("The strategies have not all had the same runs yet, so don't compare them.")
    dark = getattr(getattr(st.context, "theme", None), "type", "light") == "dark"
    charts = [c for m in CHARTS if (c := bar(rows, m, "#338ced" if dark else "#257de0"))]
    for first in range(0, len(charts), 3):
        for column, chart in zip(st.columns(3), charts[first:first + 3]):
            column.altair_chart(chart, width="stretch", alt="Average for each strategy")
    with st.expander("Averages as a table"):
        st.dataframe(rows, hide_index=True)
    if summary["verifier"]:
        st.markdown("**The shared check, tested on its own**")
        st.dataframe([{"Question": v["question_id"], "Search text": PROFILES[v["profile"]],
                       "Unsupported claims accepted": v["false_acceptance_count"],
                       "Supported claims refused": v["false_rejection_count"]}
                      for v in summary["verifier"]], hide_index=True)
    if summary["missing"]:
        with st.expander(f"Not scored yet ({len(summary['missing'])})"):
            st.dataframe(summary["missing"], hide_index=True)
