"""Task 1: prepare matter A for review under each way of organising the agents.

Usage: python -m evals.task1_run                          every approach on the review request
       python -m evals.task1_run router hierarchical      only these
       python -m evals.task1_run --case lookup router     a simple question instead
       python -m evals.task1_run --plan-only              show the limits and team, no model calls

Every run starts from a fresh copy of the 6 April matter, so no approach sees another's
work. Each saves its brief, plan, trace and state in results/task1/, and summary.csv is
rebuilt from every saved run. Whether a brief is good is for a person to judge.
"""
import argparse
import csv
import json
import time
from datetime import datetime

from lcf.config import DATA_ROOT, PROJECT_ROOT, Settings
from lcf.library import Library, read_jsonl
from lcf.llm import make_client, make_quick_client
from lcf.orchestrate import AGENTS, SYSTEMS, run_system
from lcf.prompts import firm_system
from lcf.store import Store
from lcf.story import load_actors, load_initial, make_actor
from lcf.tools import MATTER_TOOLS, Tools
from evals.task1_metrics import measure

OUT = PROJECT_ROOT / "results/task1"
MODEL_CALLS, TOOL_CALLS, SECONDS = 20, 40, 420  # the story's own limits, equal for everyone


def request(case: str) -> tuple[str, str]:
    """The person asking and their words."""
    if case == "lookup":
        return "nisha", "How much does Aster say it has received, and against what invoice amount?"
    asked = next(r for r in read_jsonl(DATA_ROOT / "story/requests.jsonl")
                 if r["request_id"] == "S01")
    return asked["actor_id"], asked["text"]


def run(system: str, case: str, library: Library, settings: Settings) -> dict:
    person_id, goal = request(case)
    person = load_actors(DATA_ROOT)[person_id]
    actor, matter = make_actor(person), person["allowed_matters"][0]
    folder = OUT / f"{case}-{system}-{datetime.now():%Y%m%d-%H%M%S}"
    folder.mkdir(parents=True)
    store = Store(folder / "state.db")
    try:
        load_initial(store, DATA_ROOT)
        tools = Tools(store, actor, available=MATTER_TOOLS, max_calls=TOOL_CALLS, matter=matter,
                      library=library)
        started = time.time()
        result = run_system(system, store, tools, make_client(settings), run_id="task1", goal=goal,
                            quick_client=make_quick_client(settings), max_model_calls=MODEL_CALLS,
                            deadline=started + SECONDS,
                            system_prompt=firm_system(person["name"], person["role"]))
        plan = (store.get_value("plan:task1") or {}).get("plan", {})
        report = {"system": system, "case": case, "person": person_id, "goal": goal,
                  "model": settings.model, **result, "plan": plan, "trace": store.trace(),
                  "usage": {**store.usage(), "elapsed_seconds": round(time.time() - started, 1)}}
    finally:
        store.close()
    (folder / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    steps = "\n".join(f"{n}. {s['agent']} (after {', '.join(s['depends_on']) or 'nothing'}): "
                      f"{s['goal']}" for n, s in enumerate(plan.get("steps", []), 1))
    (folder / "brief.md").write_text(
        f"# {case}: {system}\n\n## Plan\n\n{steps or 'One agent, no plan.'}\n\n"
        f"## Answer ({result['outcome']})\n\n{result['answer']}\n\n"
        f"Sources: {', '.join(result['evidence_ids']) or 'none'}\n", encoding="utf-8")
    return report


def summarise() -> list[dict]:
    rows = []
    for path in sorted(OUT.glob("*/report.json")):
        saved = json.loads(path.read_text(encoding="utf-8"))
        row = measure(path, {"case_id": saved["case"], "result": saved, "passed": "",
                             "failed_checks": []})
        trace = saved["trace"]
        rows.append({
            "run": path.parent.name, "system": saved["system"], "model": saved["model"],
            "outcome": saved["outcome"], "sources": len(saved["evidence_ids"]),
            "agents": " ".join(e["agent"] for e in trace if e["type"] == "step_finished"),
            "ran_together": sum(e["type"] == "wave" and e["together"] for e in trace),
            "analyses_opened": sum(e["type"] == "tool_call" and e["tool"] == "read_unit"
                                   for e in trace),
            **{k: v for k, v in row.items()
               if k not in ("results_file", "trial", "passed", "failed_checks")}})
    if rows:
        with (OUT / "summary.csv").open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=rows[0])
            writer.writeheader()
            writer.writerows(rows)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("systems", nargs="*", metavar="SYSTEM", help=", ".join(SYSTEMS))
    parser.add_argument("--case", choices=("review", "lookup"), default="review")
    parser.add_argument("--plan-only", action="store_true")
    options = parser.parse_args()
    if set(options.systems) - set(SYSTEMS):
        parser.error(f"choose from {', '.join(SYSTEMS)}")
    if options.plan_only:
        print(request(options.case)[1])
        print(f"Limits: {MODEL_CALLS} model calls, {TOOL_CALLS} tool calls, {SECONDS} seconds")
        for name, about in AGENTS.items():
            print(f"{name}: {', '.join(about['tools'])}")
        raise SystemExit
    settings, library = Settings.from_env(), Library(DATA_ROOT)
    for system in options.systems or SYSTEMS:
        print(f"{options.case}: {system} ...", flush=True)
        report = run(system, options.case, library, settings)
        usage = report["usage"]
        print(f"   {report['outcome']}, {usage['model_calls']} model calls, "
              f"{usage['tool_calls']} tool calls, {usage['elapsed_seconds']} seconds, "
              f"{len(report['evidence_ids'])} sources", flush=True)
    summarise()
    print(f"Saved in {OUT}")
