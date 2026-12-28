"""The Results screen: charts of the saved experiments. Every number is read from a results file."""
from __future__ import annotations

import json

import altair as alt
import pandas as pd
import streamlit as st

from lcf.config import PROJECT_ROOT, Settings, model_folder

RESULTS = PROJECT_ROOT / "results"
TEAMS = {"single": "Single agent", "sequential": "Sequential", "parallel": "Parallel",
         "router": "Router", "evaluator": "Evaluator", "hierarchical": "Hierarchical",
         "orchestrator": "Orchestrator", "dynamic": "Adaptive plan"}
JOBS = {"brief": "Write a brief", "arrival": "Brief, with news arriving",
        "lookup": "Look up one fact"}
MEMORIES = {"casefile": "Case file (ours)", "summary": "Running summary",
            "recent": "Recent only", "full": "Full history", "search": "Search past work"}
EXPERIMENTS = {
    "benchmark": ("Common cases", "The 12 supplied cases, once on each system."),
    "repeats": ("Repeats", "Two cases run three times, to see how steady the results are."),
    "ablation": ("Memory on and off", "The proposed system with its saved memory switched off."),
    "budget": ("Small budget", "The same cases with only a few model calls allowed."),
    "prompts": ("Prompts", "Final cases that were never used for tuning."),
}
ROWS = {"baseline": "Baseline", "proposed": "Proposed", "with_memory": "With memory",
        "without_memory": "Without memory", "final_static": "Original prompt",
        "final_manual": "Manual prompt", "final_automatic": "Automatic prompt"}
JUDGES = {"final_outcome": "Final outcome only", "state_rules": "Fixed rules",
          "model_judge": "Model judge", "hybrid": "Rules and judge"}
PASS, FAIL, MUTED = "#0aac23", "#dc3c3d", "#6b6b6b"


@st.cache_data(ttl=30, show_spinner=False)
def table(path: str) -> pd.DataFrame:
    file = RESULTS / path
    return pd.read_csv(file) if file.exists() else pd.DataFrame()


@st.cache_data(ttl=30, show_spinner=False)
def case_runs(model: str) -> pd.DataFrame:
    """One row for each saved case run of Task 5."""
    base, rows = RESULTS / "task5" / model, []
    for path in sorted(base.glob("*/*/*-t*.json")):
        group, name = path.relative_to(base).parts[:2]
        case, trial = path.stem.rsplit("-t", 1)
        key = name.rsplit("-", 1)[0] if group == "prompts" else name
        if group not in EXPERIMENTS or (group == "prompts" and not key.startswith("final_")):
            continue
        record = json.loads(path.read_text(encoding="utf-8"))[0]
        result = record.get("result") or {}
        usage = result.get("usage") or {}
        rows.append({
            "group": group, "System": ROWS.get(key, key.replace("_", " ").capitalize()),
            "case": case, "trial": int(trial),
            "Result": "Passed" if record["passed"] else "Failed",
            "Why": ", ".join(record.get("failed_checks") or []) or record.get("error") or "",
            "model_calls": usage.get("model_calls"),
            "tokens": (usage.get("input_tokens") or 0) + (usage.get("output_tokens") or 0),
            "seconds": record.get("wall_seconds"), "actions": len(result.get("ledger") or []),
            "violations": result.get("policy_violations") or 0})
    return pd.DataFrame(rows)


def pick_model(models, label: str, key: str) -> str:
    """Which model's results to show. Opens on the model in use, so results are never mixed."""
    models = sorted(models)
    current = model_folder(Settings.from_env().model)
    index = next((i for i, m in enumerate(models) if model_folder(m) == current), 0)
    return st.selectbox(label, models, index=index, key=key) if len(models) > 1 else models[0]


def bars(data: pd.DataFrame, name: str, value: str, title: str, top: float | None = None,
         form: str = ",.0f"):
    """One measure as horizontal bars, each with its number at the end."""
    data = data[[name, value]].dropna()
    limit = float(top or data[value].max() or 1)
    base = alt.Chart(data).encode(
        y=alt.Y(f"{name}:N", sort=None, title=None,
                axis=alt.Axis(ticks=False, domain=False, labelLimit=170, labelOverlap=False)),
        x=alt.X(f"{value}:Q", axis=None, scale=alt.Scale(domain=[0, limit * 1.25])),
        tooltip=[alt.Tooltip(f"{name}:N", title="Setup"),
                 alt.Tooltip(f"{value}:Q", title=title, format=form)])
    return (base.mark_bar(size=16, cornerRadiusEnd=4)
            + base.mark_text(align="left", dx=6, fontSize=13, fontWeight=600, color=ink()).encode(
                text=alt.Text(f"{value}:Q", format=form))).properties(height=alt.Step(32))


def cards(data: pd.DataFrame, name: str, measures: list[tuple]) -> None:
    """A row of small charts: (column, title, note, top of the scale, number format)."""
    measures = [m for m in measures if m[0] in data and data[m[0]].notna().any()]
    for first in range(0, len(measures), 2):
        for place, (value, title, note, top, form) in zip(st.columns(2), measures[first:first + 2]):
            with place.card(title, caption=note):
                shown = "; ".join(f"{r[name]} {r[value]:{form}}" for _, r in data.iterrows()
                                  if pd.notna(r[value]))
                st.altair_chart(bars(data, name, value, title, top, form), width="stretch",
                                alt=f"{title}: {shown}")


def best(data: pd.DataFrame, name: str, value: str) -> str:
    """Who scored highest, naming every tie."""
    return " and ".join(data.loc[data[value] == data[value].max(), name])


def tiles(data: pd.DataFrame, alt_text: str):
    """A pass or fail tile for each case, marked with a sign as well as a colour."""
    many = data["trial"].nunique() > 1
    data = data.assign(
        Case=[f"{c} run {t}" if many else c for c, t in zip(data["case"], data["trial"])],
        Sign=data["Result"].map({"Passed": "✓", "Failed": "✕"}))
    base = alt.Chart(data).encode(
        x=alt.X("Case:N", title=None, scale=alt.Scale(paddingInner=0.06),
                axis=alt.Axis(orient="top", ticks=False, domain=False, labelAngle=0)),
        y=alt.Y("System:N", title=None, sort=list(ROWS.values()),
                scale=alt.Scale(paddingInner=0.12),
                axis=alt.Axis(ticks=False, domain=False, labelLimit=170)),
        tooltip=["System:N", "Case:N", "Result:N", alt.Tooltip("Why:N", title="Failed check"),
                 alt.Tooltip("model_calls:Q", title="Model calls")])
    chart = (base.mark_rect(cornerRadius=4).encode(color=alt.Color(
        "Result:N", scale=alt.Scale(domain=["Passed", "Failed"], range=[PASS, FAIL]),
        legend=alt.Legend(orient="bottom", title=None)))
        + base.mark_text(color="white", fontSize=17, fontWeight=700).encode(text="Sign:N"))
    st.altair_chart(chart.properties(height=alt.Step(44)), width="stretch", alt=alt_text)


def teams_section() -> None:
    saved = [t for f in sorted(RESULTS.glob("patterns*/patterns.csv"))
             if not (t := table(f"{f.parent.name}/{f.name}")).empty]
    if not saved:
        st.caption("No saved runs yet.")
        return
    data = pd.concat(saved, ignore_index=True)
    st.subheader("Does a team of agents beat one agent?")
    model = pick_model(data["model"].unique(), "Model used in these runs", "results-teams-model")
    data = data[data["model"] == model]
    jobs = [j for j in JOBS if j in set(data["case"])]
    job = st.segmented_control("Task given to the agents", jobs, format_func=JOBS.get,
                               default=jobs[0], required=True, key="results-job")
    rows = data[data["case"] == job].copy()
    rows["Approach"] = pd.Categorical(rows["pattern"].map(TEAMS), list(TEAMS.values()), ordered=True)
    rows = rows.sort_values("Approach").astype({"Approach": str})
    rows["tokens"] = rows["input_tokens"] + rows["output_tokens"]
    hard = rows["strict_passed"].notna().any()
    score, total = ("strict_passed", "strict_checks") if hard else ("checks_passed", "checks")
    top = int(rows[total].max())
    each = rows.groupby("Approach", sort=False)[score].apply(lambda v: [int(x) for x in v])
    runs = max(map(len, each))
    rows = rows.groupby("Approach", sort=False)[
        [score, "model_calls", "tokens", "seconds"]].mean().reset_index()
    cheap = rows.loc[rows["model_calls"].idxmin()]
    level = rows[score].nunique() == 1
    if runs > 1:  # one good run is not a result: say what each run scored
        st.markdown(f"**Averages of {runs} runs.** Scores in each run, out of {top}: "
                    + "; ".join(f"{name} {', '.join(map(str, v))}" for name, v in each.items())
                    + f". {cheap['Approach']} used the fewest model calls on average.")
    else:
        st.markdown((f"**All {len(rows)} approaches scored {rows[score].max():.0f} of {top}.** "
                     if level else f"**{best(rows, 'Approach', score)} scored highest: "
                     f"{rows[score].max():.0f} of {top}.** ")
                    + f"{cheap['Approach']} used the fewest model calls "
                    f"({cheap['model_calls']:.0f}); the most was {rows['model_calls'].max():.0f}.")
    cards(rows, "Approach", [
        (score, "Harder checks passed" if hard else "Checks passed",
         f"Out of {top}, higher is better", top, ".1f" if runs > 1 else ".0f"),
        ("model_calls", "Model calls", "Lower is cheaper", None, ".0f"),
        ("tokens", "Tokens", "Lower is cheaper", None, ",.0f"),
        ("seconds", "Seconds", "Includes waiting for the free tier's limit", None, ".0f")])


def memory_section() -> None:
    data = table("task2/summary.csv")
    if data.empty:
        st.caption("No saved runs yet.")
        return
    st.subheader("What should an agent remember?")
    several = data["model"].value_counts()
    main = pick_model(several[several > 1].index if (several > 1).any() else several.index,
                      "Model used in these runs", "results-memory-model")
    rows = data[data["model"] == main].copy()
    rows["Memory"] = pd.Categorical(rows["strategy"].map(MEMORIES), list(MEMORIES.values()),
                                    ordered=True)
    rows = rows.sort_values("Memory").astype({"Memory": str})
    tops = {}
    for column in ("accuracy", "recall", "lost"):
        parts = rows[column].str.split("/", expand=True).astype(float)
        rows[column], tops[column] = parts[0], parts[1].max()
    st.markdown(f"**{best(rows, 'Memory', 'accuracy')} answered best.** "
                f"{best(rows, 'Memory', 'recall')} recalled the most facts. "
                f"Private details leaked: {int(rows['leaks'].sum())}.")
    cards(rows, "Memory", [
        ("accuracy", "Answer points", f"Out of {tops['accuracy']:.0f}, higher is better",
         tops["accuracy"], ".0f"),
        ("recall", "Needed facts recalled", f"Out of {tops['recall']:.0f}, higher is better",
         tops["recall"], ".0f"),
        ("context_characters", "Text given to the model", "Characters, lower is cheaper", None,
         ",.0f"),
        ("input_tokens", "Input tokens", "Lower is cheaper", None, ",.0f")])
    st.caption(f"{int(rows['requests'].max())} requests, one run each, on {main}.")


def quality_section(runs: pd.DataFrame, model: str) -> None:
    st.subheader("Which cases does each system get right?")
    if runs.empty:
        st.caption("No saved runs yet.")
        return
    here = [g for g in EXPERIMENTS if g in set(runs["group"])]
    group = st.segmented_control("Experiment", here, default=here[0], required=True,
                                 format_func=lambda g: EXPERIMENTS[g][0], key="results-experiment")
    rows = runs[runs["group"] == group]
    order = [r for r in dict.fromkeys([*ROWS.values(), *rows["System"]]) if r in set(rows["System"])]
    passed = {s: (int((mine["Result"] == "Passed").sum()), len(mine))
              for s in order for mine in [rows[rows["System"] == s]]}
    summary = ", ".join(f"{s} {a} of {b}" for s, (a, b) in passed.items())
    st.markdown(f"{EXPERIMENTS[group][1]} **Passed: {summary}.**")
    with st.container(border=True):
        tiles(rows, f"Cases passed: {summary}")
    if group in ("benchmark", "repeats", "budget", "ablation"):
        st.caption("Hover over a tile to see which check failed. Some fail only because a field "
                   "was given another name, not because the answer was wrong.")
    means = rows.groupby("System")[["model_calls", "tokens"]].mean().loc[order].reset_index()
    cards(means, "System", [("model_calls", "Model calls a run", "Lower is cheaper", None, ".1f"),
                            ("tokens", "Tokens a run", "Lower is cheaper", None, ",.0f")])
    judges = table(f"task5/{model}/evaluators.csv")
    if judges.empty:
        return
    st.subheader("Can an automatic check spot a failed run?")
    judges["Evaluator"] = judges["evaluator"].map(JUDGES).fillna(judges["evaluator"])
    judges["Caught"], judges["Missed"] = judges["correct_flags"], judges["missed"]
    total = int(judges["true_failures"].max())
    top = judges.loc[judges["Caught"].idxmax()]
    outcome = int(judges.loc[judges["evaluator"] == "final_outcome", "Caught"].sum())
    st.markdown(f"**The best check caught {int(top['Caught'])} of {total} failed runs.** "
                f"Looking only at the reported outcome caught {outcome}.")
    long = judges.melt("Evaluator", ["Caught", "Missed"], "Result", "Runs")
    long["order"] = long["Result"].map({"Caught": 0, "Missed": 1})
    base = alt.Chart(long).encode(
        y=alt.Y("Evaluator:N", sort=list(JUDGES.values()), title=None,
                axis=alt.Axis(ticks=False, domain=False, labelLimit=170)),
        x=alt.X("Runs:Q", stack="zero", axis=None), order="order:Q",
        tooltip=["Evaluator:N", "Result:N", "Runs:Q"])
    blue = "#338ced" if dark() else "#257de0"
    chart = base.mark_bar(size=22, cornerRadius=4).encode(color=alt.Color(
        "Result:N", scale=alt.Scale(domain=["Caught", "Missed"], range=[blue, MUTED]),
        legend=alt.Legend(orient="bottom", title=None)))
    numbers = alt.Chart(long[long["Runs"] > 0]).mark_text(
        color="white", fontWeight=700, align="right", dx=-8).encode(
        y=alt.Y("Evaluator:N", sort=list(JUDGES.values())), x=alt.X("Runs:Q", stack="zero"),
        order="order:Q", text="Runs:Q")
    with st.container(border=True):
        st.altair_chart((chart + numbers).properties(height=alt.Step(38)), width="stretch",
                        alt="Failed runs caught: " + "; ".join(
                            f"{r['Evaluator']} {r['Caught']} of {total}"
                            for _, r in judges.iterrows()))


def dark() -> bool:
    return getattr(getattr(st.context, "theme", None), "type", "light") == "dark"


def ink() -> str:
    """The text colour for numbers drawn on a chart."""
    return "#efefef" if dark() else "#191919"


def results_screen() -> None:
    models = sorted(p.name for p in (RESULTS / "task5").glob("*") if p.is_dir())
    model = pick_model(models, "Model used in the quality runs", "results-model") if models else ""
    runs = case_runs(model) if model else pd.DataFrame()
    if not runs.empty:
        main = runs[runs["group"] == "benchmark"]
        best_runs = main[main["System"] == ROWS["proposed"]]
        with st.container(horizontal=True):
            if not best_runs.empty:
                st.metric("Common cases passed (proposed)",
                          f"{(best_runs['Result'] == 'Passed').sum()} of {len(best_runs)}",
                          border=True)
            st.metric("Case runs saved", len(runs), border=True)
            st.metric("Access rules broken", int(runs["violations"].sum()), border=True)
            repeat = runs[(runs["group"] == "repeats") & (runs["actions"] > 0)]
            st.metric("Actions saved twice", int((repeat["actions"] > 1).sum()), border=True,
                      help="Repeated runs that crash and restart in the middle of saving.")
    section = st.segmented_control(
        "What to compare", ["Teams of agents", "Memory", "Quality and checks"],
        default="Teams of agents", required=True, key="results-section")
    if section == "Teams of agents":
        teams_section()
    elif section == "Memory":
        memory_section()
    else:
        quality_section(runs, model)
    st.caption("Read from the saved result files. Most setups ran once, so small differences "
               "mean little.")


def workflow_charts(rows: list[dict]) -> None:
    """Task 4: the three workflows side by side, one case at a time."""
    data = pd.DataFrame(rows)
    data["case"] = data["run"].str.split("-").str[0]
    data["Workflow"] = data["run"].str.split("-").str[1].str.capitalize()
    cases = list(dict.fromkeys(data["case"]))
    case = st.segmented_control("Case", cases, default=cases[0], required=True, key="story-case",
                                format_func=lambda c: c.replace("_", " ").capitalize())
    mine = data[data["case"] == case].copy()
    models = sorted(mine["run"].str.split("-", n=2).str[2].unique())
    model = pick_model(models, "Model", "story-model")
    mine = mine[mine["run"].str.split("-", n=2).str[2] == model]
    for column in ("recall_in_window", "unnecessary", "model_calls", "duplicate_effects"):
        mine[column] = pd.to_numeric(mine[column], errors="coerce")
    mine = mine.set_index("Workflow").reindex(
        [w for w in ("Reactive", "Proactive", "Adaptive") if w in set(mine["Workflow"])]).reset_index()
    cards(mine, "Workflow", [
        ("recall_in_window", "Needed changes found in time", "Higher is better", 1, ".0%"),
        ("unnecessary", "Unnecessary proposals", "Lower is better", None, ".0f"),
        ("model_calls", "Model calls", "Lower is cheaper", None, ".0f"),
        ("duplicate_effects", "Actions saved twice", "Should be zero", 1, ".0f")])
