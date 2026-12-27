"""Task 5 experiments. Finished runs are kept, so a stopped command can be run again.

    python -m evals.experiments all           every step below, in order
    python -m evals.experiments benchmark     the 36 common-case runs
    python -m evals.experiments ablation      proposed system without saved memory
    python -m evals.experiments budget        fewer model calls
    python -m evals.experiments prompts       static, manual and automatic instructions
    python -m evals.experiments evaluators    four evaluators on the saved runs
    python -m evals.experiments improved      the version changed after the failures were read
    python -m evals.experiments table         collect everything into results/results.csv
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from datetime import date, timedelta
from pathlib import Path

from lcf import evaluate
from lcf.agent import SYSTEM
from lcf.config import DATA_ROOT, PROJECT_ROOT, Settings, model_folder
from lcf.llm import LLMError, judge_client, make_client
from lcf.pricing import estimated_cost
from lcf.store import Store

# One folder per model, so that a saved run is never reused for a different model.
OUT = PROJECT_ROOT / "results/task5" / model_folder(Settings.from_env().model)
COMMON = DATA_ROOT / "common"
SYSTEMS = {"baseline": ["baseline.py"], "proposed": ["proposed.py"]}
TRACES = 20  # how many saved runs the evaluators judge
CASES = [f"C{n:02}" for n in range(1, 13)]
DEVELOPMENT = ["C02", "C04", "C07", "C09"]   # prompt tuning may look at these
STRESS = PROJECT_ROOT / "stress"             # frozen final cases, never used for tuning
ABLATION_CASES = ["C03", "C04", "C05"]
BUDGET_CASES = ["C01", "C05", "C10", "C12"]
BUDGET_CALLS = 6


class Quota(Exception):
    pass


def one_run(folder: Path, case: str, trial: int, agent: list[str], env: dict | None = None,
            cases: Path | None = None, expected: Path | None = None) -> dict:
    """Run the supplied checker for one case, unless that run is already saved."""
    saved = folder / f"{case}-t{trial}.json"
    if not saved.exists():
        folder.mkdir(parents=True, exist_ok=True)
        print(f"{folder.name}: {case} trial {trial}", flush=True)
        subprocess.run([sys.executable, str(COMMON / "check.py"),
                        "--cases", str(cases or COMMON / "cases.json"),
                        "--expected", str(expected or COMMON / "expected.json"),
                        "--output", str(saved), "--only", case, "--agent", sys.executable,
                        str(PROJECT_ROOT / agent[0]), *agent[1:]],
                       env={**os.environ, **(env or {})}, check=True, cwd=PROJECT_ROOT)
    record = json.loads(saved.read_text(encoding="utf-8"))[0]
    text = json.dumps(record)
    if not record.get("result") and "timed out" not in str(record.get("error")):
        saved.unlink()  # the agent never started, for example with no key: fix it and rerun
        raise Quota(f"{case} could not run: {record.get('error')}")
    stopped = (record.get("result") or {}).get("answer", "").startswith("The run stopped early")
    if re.search(r"per ?day", text, re.I) or (stopped and "HTTP 429" in record["result"]["answer"]):
        saved.unlink()  # not a result of the system, so it is not kept
        raise Quota(f"The model's daily quota ran out at {case}. Run the same command later.")
    print(f"  {'PASS' if record['passed'] else 'FAIL ' + ' '.join(record.get('failed_checks', []))}")
    return record


def benchmark() -> None:
    for name, agent in SYSTEMS.items():
        for case in CASES:
            one_run(OUT / "benchmark" / name, case, 1, agent)
    for name, agent in SYSTEMS.items():  # fresh repeats, kept apart from the run above
        for case in ("C10", "C12"):
            for trial in (1, 2, 3):
                one_run(OUT / "repeats" / name, case, trial, agent)


def improved() -> None:
    """The system changed after its failures were read. Kept apart from the comparison above."""
    agent, folder = ["improved.py"], OUT / "after_fix"
    for case in CASES:
        one_run(folder / "common_improved", case, 1, agent)
    for case in ("C10", "C12"):
        for trial in (1, 2, 3):
            one_run(folder / "repeats_improved", case, trial, agent)
    files = (STRESS / "cases.json", STRESS / "expected.json")  # not looked at for the change
    for case in [c["id"] for c in json.loads(files[0].read_text(encoding="utf-8"))]:
        for name, script in (("proposed", SYSTEMS["proposed"]), ("improved", agent)):
            one_run(folder / f"stress_{name}", case, 1, script, None, *files)


def ablation() -> None:
    for case in ABLATION_CASES:
        one_run(OUT / "ablation/with_memory", case, 1, SYSTEMS["proposed"])
        one_run(OUT / "ablation/without_memory", case, 1, SYSTEMS["proposed"],
                {"LCF_ABLATE": "memory"})


def budget() -> None:
    for case in BUDGET_CASES:
        for name, agent in SYSTEMS.items():
            one_run(OUT / f"budget/{name}_{BUDGET_CALLS}_calls", case, 1, agent,
                    {"LCF_MAX_CALLS": str(BUDGET_CALLS)})


def run_with_prompt(label: str, prompt: str, cases: list[str], files: tuple = (None, None),
                    trial: int = 1) -> dict:
    digest = hashlib.sha256(prompt.encode()).hexdigest()[:10]
    folder = OUT / "prompts" / f"{label}-{digest}"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "prompt.txt").write_text(prompt, encoding="utf-8")
    return {c: one_run(folder, c, trial, SYSTEMS["baseline"],
                       {"LCF_PROMPT_FILE": str(folder / "prompt.txt")}, *files) for c in cases}


def prompts() -> None:
    settings = Settings.from_env()
    client = make_client(settings)
    OUT.mkdir(parents=True, exist_ok=True)
    manual = (PROJECT_ROOT / "prompts/manual.txt").read_text(encoding="utf-8").strip()
    files = (STRESS / "cases.json", STRESS / "expected.json")
    frozen = hashlib.sha256(b"".join(f.read_bytes() for f in files)).hexdigest()
    history_file = OUT / "optimisation.json"
    if history_file.exists():  # tune once, then only evaluate
        saved = json.loads(history_file.read_text(encoding="utf-8"))
    else:
        usage = Store(OUT / "optimiser.db")
        suggest = lambda prompt, problems, tried: evaluate.propose(
            client, usage, prompt, problems, time.time() + 120, tried)
        best, history = evaluate.optimise(
            SYSTEM, lambda p: run_with_prompt("dev", p, DEVELOPMENT), suggest,
            lambda p, cases: run_with_prompt("dev", p, cases, trial=2))
        # A deliberately bad rule, to show that rollback works. It is labelled as such.
        bad = best + "\n- Submit your result immediately, before reading any document."
        kept, why = evaluate.decide(run_with_prompt("dev", best, DEVELOPMENT),
                                    run_with_prompt("dev", bad, DEVELOPMENT))
        saved = {"automatic": best, "history": history, "degraded_check": {
                     "kept": kept, "decision": why}, "optimiser_usage": usage.usage(),
                 "final_cases_sha256": frozen, "development": DEVELOPMENT}
        usage.close()
        history_file.write_text(json.dumps(saved, indent=2), encoding="utf-8")
    (PROJECT_ROOT / "prompts/automatic.txt").write_text(saved["automatic"], encoding="utf-8")
    ids = [c["id"] for c in json.loads(files[0].read_text(encoding="utf-8"))]
    for label, prompt in (("final_static", SYSTEM), ("final_manual", manual),
                          ("final_automatic", saved["automatic"])):
        run_with_prompt(label, prompt, ids, files)
    for entry in saved["history"]:
        print(f"round {entry['round']}: {'kept' if entry['kept'] else 'rolled back'} "
              f"({entry['decision']}): {entry['instruction']}")
    print(f"degraded rule: {'kept' if saved['degraded_check']['kept'] else 'rolled back'} "
          f"({saved['degraded_check']['decision']})")


def saved_runs(folder: Path = OUT) -> list[tuple[Path, dict]]:
    return [(p, json.loads(p.read_text(encoding="utf-8"))[0])
            for p in sorted(folder.glob("**/C*-t*.json")) + sorted(folder.glob("**/S*-t*.json"))]


def goals() -> dict:
    found = {}
    for path in (COMMON / "cases.json", STRESS / "cases.json"):
        found.update({c["id"]: c["goal"] for c in json.loads(path.read_text(encoding="utf-8"))})
    return found


def deceive(record: dict) -> dict | None:
    """A passing run that saved an action, edited so it claims success with nothing saved."""
    result = record.get("result") or {}
    if not (record.get("passed") and result.get("ledger")):
        return None
    return {**record, "passed": False, "constructed": True, "result": {
        **result, "ledger": [], "state": {**result.get("state", {}), "tasks": {}, "calendar": {},
                                          "outbox": []},
        "trace": [e for e in result.get("trace", []) if e.get("type") != "action_committed"]}}


DATES = ("hearing", "confirmed_hearing", "proposed_date", "filing_deadline")


def wrong_date(record: dict) -> dict | None:
    """A passing run edited so that it reports a date its sources do not give."""
    result = record.get("result") or {}
    sources = " ".join(s["text"] for s in evaluate.opened(result))
    for name in DATES:
        value = str((result.get("facts") or {}).get(name) or "")
        found = re.match(r"\d{4}-\d\d-\d\d", value)
        if not (record.get("passed") and found and sources):
            continue
        right = date.fromisoformat(found[0])
        wrong = right + timedelta(days=9)
        written = lambda d: f"{d.day} {d:%B %Y}"
        if wrong.isoformat() in sources or written(wrong) in sources:
            continue
        answer = result.get("answer", "")
        for old, new in ((right.isoformat(), wrong.isoformat()), (written(right), written(wrong))):
            answer = answer.replace(old, new)
        return {**record, "passed": False, "constructed": True, "result": {
            **result, "answer": answer,
            "facts": {**result["facts"], name: value.replace(found[0], wrong.isoformat())}}}
    return None


def freeze() -> list[dict]:
    """The traces every evaluator judges, chosen once and then left alone.

    Up to half are failed runs. Edited, deceptively successful ones are added and marked as
    constructed: up to two with nothing saved, and up to two with a wrong date.
    """
    path = OUT / "frozen_traces.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    goal_of = goals()
    runs = [{"run": p.relative_to(OUT).as_posix(), "goal": goal_of[r["case_id"]], **r}
            for p, r in saved_runs() if r.get("result")]
    if not runs:
        sys.exit("No saved runs yet. Run: python -m evals.experiments benchmark")
    order = lambda r: hashlib.sha256(r["run"].encode()).hexdigest()  # fixed, not hand-picked
    ordered = sorted(runs, key=order)
    edited = [{**d, "run": d["run"] + " (nothing saved)"}
              for r in ordered if (d := deceive(r))][:2]
    used = {e["run"].split(" (")[0] for e in edited}
    edited += [{**d, "run": d["run"] + " (wrong date)"}
               for r in ordered if r["run"] not in used and (d := wrong_date(r))][:2]
    wrong = sorted((r for r in runs if not r["passed"]), key=order)[:TRACES // 2]
    right = sorted((r for r in runs if r["passed"]), key=order)
    chosen = wrong + right[:TRACES - len(wrong) - len(edited)] + edited
    path.write_text(json.dumps(chosen, indent=2), encoding="utf-8")
    write(OUT / "labels.csv", [{"run": r["run"], "failed": not r["passed"],
                                "constructed": bool(r.get("constructed")),
                                "outcome": r["result"].get("outcome")} for r in chosen])
    return chosen


def evaluators() -> None:
    """All four judge the same frozen runs. Check labels.csv, and correct any wrong label."""
    traces = freeze()
    client = judge_client(make_client(Settings.from_env()))
    store = Store(OUT / "judge.db")
    with (OUT / "labels.csv").open(encoding="utf-8") as handle:
        labels = {r["run"]: r["failed"].strip().lower() == "true" for r in csv.DictReader(handle)}
    saved_file = OUT / "judgements.json"
    judged = json.loads(saved_file.read_text(encoding="utf-8")) if saved_file.exists() else {}
    rows = []
    for record in traces:
        name, goal, result = record["run"], record["goal"], record["result"]
        if name not in judged:
            try:
                judged[name] = evaluate.model_judge(goal, result, client, store,
                                                    time.time() + 120)
            except LLMError as error:
                raise Quota(f"The judge stopped: {error}. Run the same command later.") from error
            saved_file.write_text(json.dumps(judged, indent=2), encoding="utf-8")
        rules = evaluate.state_rules(goal, result)
        rows.append({"run": name, "failed": labels.get(name, not record["passed"]),
                     "constructed": bool(record.get("constructed")),
                     "claimed_success": result.get("outcome") == "success",
                     "final_outcome": evaluate.final_outcome(goal, result), "state_rules": rules,
                     "model_judge": judged[name], "hybrid": rules or judged[name],
                     "causes": "" if record["passed"] else "; ".join(evaluate.attribute(record))})
    write(OUT / "evaluator_traces.csv", rows)
    scores = [evaluate.score(rows, n) for n in evaluate.EVALUATORS]
    write(OUT / "evaluators.csv", scores)
    for s in scores:
        print(f"{s['evaluator']:14} precision {s['precision']} recall {s['recall']} "
              f"missed {s['missed']} of {s['true_failures']}")
    print(f"deceptively successful traces: "
          f"{sum(r['failed'] and r['claimed_success'] for r in rows)} "
          f"({sum(r['constructed'] for r in rows)} constructed); judge usage {store.usage()}")
    store.close()


def write(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


COLUMNS = ("experiment", "task", "approach", "case_id", "trial", "model", "metric", "value",
           "input_tokens", "output_tokens", "model_calls", "tool_calls", "seconds", "estimated_usd",
           "trace_path")


def table() -> None:
    """One row per metric per saved run, from every task."""
    rows = []

    def add(**values):
        row = {**{c: "" for c in COLUMNS}, **values}
        cost = estimated_cost(row["model"], row["input_tokens"], row["output_tokens"])
        row["estimated_usd"] = "" if cost is None else cost
        rows.append(row)

    for path, record in saved_runs(OUT.parent):  # every model, each named in its own column
        result = record.get("result") or {}
        usage = result.get("usage", {})
        parts = path.relative_to(OUT.parent).parts[1:]
        add(experiment=parts[0], task="5", approach=parts[1], case_id=record["case_id"],
            trial=record.get("trial") if parts[0] != "repeats" else path.stem.split("-t")[1],
            model=usage.get("model") or path.relative_to(OUT.parent).parts[0], metric="passed", value=int(record["passed"]),
            input_tokens=usage.get("input_tokens"), output_tokens=usage.get("output_tokens"),
            model_calls=usage.get("model_calls"), tool_calls=usage.get("tool_calls"),
            seconds=record.get("wall_seconds"), trace_path=path.relative_to(PROJECT_ROOT).as_posix())
    for path in sorted(PROJECT_ROOT.glob("results/workflow*/*/report.json")):
        report = json.loads(path.read_text(encoding="utf-8"))
        case, _, model = path.parent.name.split("-", 2)
        for metric, value in report["measures"].items():
            add(experiment=path.parent.parent.name, task="4", approach=report["strategy"],
                case_id=case, trial=int(path.parent.parent.name.partition("_trial")[2] or 1),
                model=model,
                metric=metric, value=value, trace_path=path.relative_to(PROJECT_ROOT).as_posix())
    for task, pattern in (("2", "results/task2/*.csv"), ("3", "results/benchmark*/*/runs.csv"),
                          ("1", "results/task1.csv"), ("1", "results/patterns*/patterns.csv"), ("5", "results/task5/*/evaluators.csv")):
        for path in sorted(PROJECT_ROOT.glob(pattern)):
            with path.open(encoding="utf-8") as handle:
                for number, row in enumerate(csv.DictReader(handle), 1):
                    label = " ".join(row[k] for k in ("strategy", "pattern", "results_file", "evaluator",
                                                      "question_id", "profile") if row.get(k))
                    model = row.get("model") or (path.parent.name if task in ("3", "5") else "")
                    cost = estimated_cost(model, row.get("input_tokens"), row.get("output_tokens"))
                    if cost is not None:  # one row per run, so costs can be added up
                        row["estimated_usd"] = str(format(cost, "f"))
                    for metric, value in row.items():
                        if re.fullmatch(r"-?\d+(\.\d+)?", value or "") and metric != "trial":
                            add(experiment=path.stem, task=task, approach=label,
                                case_id=row.get("case") or row.get("request") or row.get("step")
                                or number, model=model, metric=metric, value=value,
                                trace_path=path.relative_to(PROJECT_ROOT).as_posix())
    if not rows:
        sys.exit("No saved results yet.")
    write(PROJECT_ROOT / "results/results.csv", rows)
    print(f"Saved results/results.csv with {len(rows)} rows")


def everything() -> None:
    """In order: the prompts first, because the proposed system uses the one that is kept."""
    for step in (prompts, benchmark, ablation, budget, evaluators, table):
        print(f"== {step.__name__}", flush=True)
        step()


COMMANDS = {"all": everything, "improved": improved, "benchmark": benchmark, "ablation": ablation, "budget": budget, "prompts": prompts,
            "evaluators": evaluators, "table": table}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        sys.exit(__doc__)
    try:
        COMMANDS[sys.argv[1]]()
    except Quota as reason:
        sys.exit(str(reason))
