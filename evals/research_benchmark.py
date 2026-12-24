"""The Task 3 comparison: four strategies, R01 and R02, both retrieval profiles.

Usage: python -m evals.research_benchmark                      all 16 runs
       python -m evals.research_benchmark react R01            only what you name
       python -m evals.research_benchmark --summary            rebuild the tables, no model calls
       add --again to redo finished runs
       add --trial=2 for a second trial, kept apart in results/benchmark_trial2/

Every run starts from the same copy of the case file, in its own folder, saves no
memory, and uses the same model and budget. A run stopped by quota or network is
continued from its checkpoint when you run the command again.
Results: results/benchmark/<model>/ (runs.csv, strategies.csv, verifier.csv).
"""
from __future__ import annotations

import csv
import json
import shutil
import sys
import time
from pathlib import Path

from lcf.config import DATA_ROOT, PROJECT_ROOT, Settings, model_folder
from lcf.investigation.evidence import Retriever
from lcf.investigation.graphs import STRATEGIES, deadline
from lcf.investigation.runner import CURRENT, deliver, run_one
from lcf.investigation.state import BUDGET, isolated_store
from lcf.library import PROFILES, Library, read_jsonl
from lcf.llm import LLMError, judge_client, make_client
from lcf.store import Store
from lcf.story import load_actors, load_initial, make_actor

from . import research_evaluator as evaluator

OUT = PROJECT_ROOT / "results/benchmark"
QUESTIONS = ("R01", "R02")  # R03 shows changing context and is not part of the comparison
AVERAGED = ("issue_coverage", "evidence_coverage", "evidence_opened", "claim_support",
            "false_acceptance", "false_rejection", "citation_correct", "version_correct",
            "resource_precision", "resource_recall", "citation_links", "claims", "contradicted",
            "unsupported", "unresolved", "model_calls", "searches", "total_tokens", "seconds",
            "orchestration_seconds")


def read(path: Path, default=None):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def write(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2), encoding="utf-8")


def questions() -> dict:
    return {q["question_id"]: q for q in read_jsonl(DATA_ROOT / "research/questions.jsonl")}


def folder_for(model: str, strategy: str, question_id: str, profile: str, root=None) -> Path:
    return (root or OUT) / model_folder(model) / f"{question_id}-{strategy}-{profile}"


def verifier_test(model: str, question_id: str, profile: str, library, client, root=None,
                  again: bool = False) -> dict:
    """Once per question and profile. See evaluator.check_verifier."""
    path = (root or OUT) / model_folder(model) / f"verifier-{question_id}-{profile}.json"
    if (saved := read(path)) and not again:
        return saved
    work = path.with_suffix("")
    shutil.rmtree(work, ignore_errors=True)
    store = isolated_store(work)
    try:
        load_initial(store, DATA_ROOT)
        deliver(store, CURRENT)
        item = questions()[question_id]
        actor = make_actor(load_actors(DATA_ROOT)[item["actor_id"]])
        result = evaluator.check_verifier(question_id, Retriever(library, store, actor, profile),
                                          client, store, deadline())
        result.update(profile=profile, model=model, usage=store.usage())
    finally:
        store.close()
    write(path, result)
    return result


def run_config(strategy: str, question_id: str, profile: str, library, client, *, root=None,
               again: bool = False, on_step=None) -> dict:
    """Run one configuration and score it. Finished work is never paid for twice."""
    model = client.model
    folder = folder_for(model, strategy, question_id, profile, root)
    if again:
        shutil.rmtree(folder, ignore_errors=True)
    if done := read(folder / "score.json"):
        return done
    meta = read(folder / "meta.json", {"seconds": 0.0, "attempts": 0})
    saved = read(folder / "result.json")
    if not saved or saved["status"] != "finished":
        started = time.time()
        try:
            result = run_one(strategy, questions()[question_id], profile, library, client,
                             folder=folder, budget=dict(BUDGET),
                             resume=bool(saved) and (folder / "state.db").exists(),
                             on_step=on_step)
        except Exception as error:  # recorded as a failure; the other runs still go ahead
            why = f"{type(error).__name__}: {error}"
            write(folder / "failed.json", {"error": why})
            return {"strategy": strategy, "question_id": question_id, "profile": profile,
                    "model": model, "status": "failed", "error": why}
        (folder / "failed.json").unlink(missing_ok=True)
        meta = {"seconds": round(meta["seconds"] + time.time() - started, 1),
                "attempts": meta["attempts"] + 1}
        write(folder / "meta.json", meta)
        saved = result
    row = {"strategy": strategy, "question_id": question_id, "profile": profile, "model": model,
           "status": saved["status"], **meta}
    if saved["status"] != "finished":
        return {**row, "error": saved.get("error", "")}
    checklist, items = evaluator.question_reference(question_id)
    judging = Store(folder / "evaluator.db")
    marker = judge_client(client)
    try:
        verdict = evaluator.judge(saved["state"], checklist, marker, judging, deadline(180))
    except LLMError as error:
        return {**row, "status": "unscored", "error": str(error)}  # the run is kept
    finally:
        judging.close()
    row.update(evaluator.measure(saved["state"], saved["usage"], verdict, checklist, items))
    row["judge_model"] = marker.model
    write(folder / "score.json", row)
    return row


def mean(values: list):
    values = [v for v in values if v is not None]
    return round(sum(values) / len(values), 3) if values else None


def table(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    names = list(dict.fromkeys(name for row in rows for name in row))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=names)
        writer.writeheader()
        writer.writerows([{k: ";".join(v) if isinstance(v, list) else v for k, v in r.items()}
                          for r in rows])


def summarise(model: str, root=None) -> dict:
    """Tables from the saved scores only. Missing runs are listed, not guessed."""
    base = (root or OUT) / model_folder(model)
    rows, missing = [], []
    for strategy in STRATEGIES:
        for question_id in QUESTIONS:
            for profile in PROFILES:
                folder = folder_for(model, strategy, question_id, profile, root)
                if score := read(folder / "score.json"):
                    rows.append(score)
                else:
                    saved = read(folder / "result.json", {})
                    missing.append({"strategy": strategy, "question_id": question_id,
                                    "profile": profile,
                                    "status": "unscored" if saved.get("status") == "finished"
                                    else "failed" if (folder / "failed.json").exists()
                                    else saved.get("status", "not run")})
    strategies = []
    for strategy in STRATEGIES:
        mine = [r for r in rows if r["strategy"] == strategy]
        if mine:
            strategies.append({"strategy": strategy, "runs": len(mine),
                               **{name: mean([r.get(name) for r in mine]) for name in AVERAGED}})
    checks = [c for q in QUESTIONS for p in PROFILES
              if (c := read(base / f"verifier-{q}-{p}.json"))]
    verifier = [{k: c[k] for k in ("question_id", "profile", "false_acceptance",
                                   "false_acceptance_count", "false_rejection",
                                   "false_rejection_count")} for c in checks]
    table(base / "runs.csv", rows)
    table(base / "strategies.csv", strategies)
    table(base / "verifier.csv", verifier)
    return {"model": model, "finished": len(rows), "expected": len(rows) + len(missing),
            "strategies": strategies, "verifier": verifier, "missing": missing}


def show(summary: dict) -> None:
    print(f"\n{summary['finished']} of {summary['expected']} runs scored ({summary['model']})")
    for row in summary["strategies"]:
        print(f"  {row['strategy']:16} runs {row['runs']}  issues {row['issue_coverage']}  "
              f"evidence {row['evidence_coverage']}  false accept {row['false_acceptance']}  "
              f"false reject {row['false_rejection']}  calls {row['model_calls']}  "
              f"tokens {row['total_tokens']}  seconds {row['seconds']}")
    for row in summary["verifier"]:
        print(f"  verifier {row['question_id']} {row['profile']}: accepted unsupported "
              f"{row['false_acceptance_count']}, refused supported {row['false_rejection_count']}")
    if summary["missing"]:
        print("Still to do:", ", ".join(f"{m['question_id']} {m['strategy']} {m['profile']} "
                                        f"({m['status']})" for m in summary["missing"]))


def main(given: list[str]) -> None:
    again, only_summary = "--again" in given, "--summary" in given
    trial = next((g.split("=", 1)[1] for g in given if g.startswith("--trial=")), "1")
    root = None if trial == "1" else OUT.with_name(f"benchmark_trial{trial}")
    given = [g for g in given if not g.startswith("--")]
    unknown = [g for g in given if g not in (*STRATEGIES, *QUESTIONS, *PROFILES)]
    if unknown:
        sys.exit(__doc__)
    chosen = [s for s in STRATEGIES if s in given] or list(STRATEGIES)
    wanted = [q for q in QUESTIONS if q in given] or list(QUESTIONS)
    profiles = [p for p in PROFILES if p in given] or list(PROFILES)
    client = make_client(Settings.from_env())
    if only_summary:
        show(summarise(client.model, root))
        return
    library = Library(DATA_ROOT)
    for question_id in wanted:
        for profile in profiles:
            for strategy in chosen:
                print(f"{question_id} {strategy} {profile} ...", flush=True)
                row = run_config(strategy, question_id, profile, library, client, root=root, again=again)
                print(f"   {row['status']}, {row.get('model_calls', '-')} model calls")
                if row["status"] == "failed":
                    print("  ", row["error"][:300])
                elif row["status"] != "finished":
                    print("  ", row.get("error", "")[:300])
                    print("Stopped here. Run the same command later to carry on.")
                    show(summarise(client.model, root))
                    return
            try:
                verifier_test(client.model, question_id, profile, library, client, root,
                              again=again)
            except LLMError as error:
                print("   verifier test not finished:", str(error)[:300])
                show(summarise(client.model, root))
                return
    show(summarise(client.model, root))


if __name__ == "__main__":
    main(sys.argv[1:])
