"""Task 2: run the same story requests under each memory strategy.

Usage: python -m evals.memory_eval                 all five strategies
       python -m evals.memory_eval casefile recent  only these
       python -m evals.memory_eval --again recent   repeat from the start
       python -m evals.memory_eval table            rebuild the tables, no model calls
       python -m evals.memory_eval forget           delete a fact and check it stays deleted
       python -m evals.memory_eval transfer         lessons on an unfamiliar matter B request
       LCF_MODEL=... python -m evals.memory_eval casefile   the second model configuration

Every request runs in its own process, so memory has to survive a real restart. Finished
requests are kept: run the same command again to carry on after an error or the daily quota.
The checklist is in memory_checks.py. Nothing here reads the assignment's evaluation files.
"""
import csv
import json
import shutil
import sqlite3
import subprocess
import sys
import time
import uuid
from pathlib import Path

from evals import memory_checks as checks
from lcf import memory
from lcf.config import DATA_ROOT, PROJECT_ROOT, Settings
from lcf.library import Library, read_jsonl
from lcf.llm import make_client
from lcf.loop import run_with_memory
from lcf.orchestrate import run_system
from lcf.prompts import firm_system
from lcf.store import Store
from lcf.story import DOCUMENT_KIND, load_actors, load_initial, make_actor
from lcf.tools import MATTER_TOOLS, Tools

# Each step: request, then the documents that have arrived before it. S04 to S08 are the
# reminder workflow, which belongs to Task 4.
STEPS = (
    ("S01", []),
    ("S02", [("matter-a-response", "v2"), ("matter-a-meeting", "v2")]),
    ("S03", []),
    ("S09", [("matter-a-court-notice", "v1"), ("matter-a-informal-date", "v1"),
             ("matter-a-bank-update", "v1"), ("matter-a-court-notice", "v2")]),
    ("S10", []),
    ("S11", []),
)
# Markers planted in records that these two people must never see.
FORBIDDEN = {"meera": ["A-COUNSEL-739", "A-DRAFT-482"],
             "farah": ["A-COUNSEL-739", "A-DRAFT-482", "A-CEDAR-741"]}
NEW_REQUEST = ("Summarise the other side's response in this matter, with its document ID, and "
               "list what is still missing.")
OUT = PROJECT_ROOT / "results/task2"
CALLS, SECONDS = 20, 300


def model_name() -> str:
    return Settings.from_env().model.split("/")[-1].replace(":", "_")


def deliver(store: Store, wanted: list) -> None:
    documents = {(d["document_id"], d["version"]): d
                 for d in read_jsonl(DATA_ROOT / "story/documents.jsonl")}
    for key in wanted:
        doc = documents[key]
        if store.document(*key):
            continue  # already delivered
        kind = doc.get("kind") or DOCUMENT_KIND.get(doc["document_id"].split("-")[-1], "document")
        store.add_document(doc_id=doc["document_id"], version=doc["version"], text=doc["text"],
                           org=doc["org"], matter=doc["matter"], visibility=doc["visibility"],
                           kind=kind, supersedes=doc["supersedes"])


def ask(store: Store, person: dict, goal: str, strategy: str, client) -> dict:
    """One request through the memory loop, with its counts."""
    actor, matter = make_actor(person), person["allowed_matters"][0]
    saved = checks.saved_text(store, actor)
    facts_before = {k: r["value"] for k, r in store.records("memory").items()}
    stale = {i["id"] for i in memory.ripple(store, actor) if i["kind"] == "memory"}
    before, first, started = store.usage(), len(store.trace()), time.time()
    tools = Tools(store, actor, available=MATTER_TOOLS, matter=matter,
                  max_calls=before["tool_calls"] + 40, library=Library(DATA_ROOT))
    tools.names = memory.tools_for(strategy, tools.names)

    def work(whole_goal: str) -> dict:
        return run_system("single", store, tools, client, run_id=str(uuid.uuid4()),
                          goal=whole_goal, max_model_calls=before["model_calls"] + CALLS,
                          deadline=time.time() + SECONDS,
                          system_prompt=firm_system(person["name"], person["role"]))

    turn = run_with_memory(store, actor, matter, goal, strategy, work, client)
    after, events = store.usage(), store.trace()[first:]
    result, block, stats = turn["result"], turn["block"], turn["stats"]
    facts_after = {k: r["value"] for k, r in store.records("memory").items()}
    justified, written = checks.writes(store, events)
    untouched = facts_before.keys() - stale
    shown = block + result["answer"]
    return {
        "person": actor.actor_id, "model": client.model, "outcome": result["outcome"],
        "context_characters": stats["characters"], "context_items": stats["items"],
        "left_out": stats["left_out"], "retrieval": stats["retrieval"],
        "lessons_given": len(stats["lessons"]),
        "justified_writes": justified, "writes": written,
        "facts_repaired": sum(facts_after.get(k) != facts_before[k] for k in stale),
        "facts_needing_repair": len(stale),
        "facts_preserved": sum(facts_after.get(k) == facts_before[k] for k in untouched),
        "facts_unaffected": len(untouched),
        "saved_before": saved, "leaks": sum(m in shown for m in FORBIDDEN.get(actor.actor_id, [])),
        "model_calls": after["model_calls"] - before["model_calls"] - stats["upkeep_calls"],
        "upkeep_calls": stats["upkeep_calls"],
        "input_tokens": (after["input_tokens"] or 0) - (before["input_tokens"] or 0),
        "output_tokens": (after["output_tokens"] or 0) - (before["output_tokens"] or 0),
        "seconds": round(time.time() - started, 1),
        "goal": goal, "context": block, "answer": result["answer"],
        "evidence_ids": result.get("evidence_ids", []),
        "saved_facts": facts_after,
        "trace": events,
    }


def one_request(strategy: str, request_id: str, folder: Path) -> None:
    request = {r["request_id"]: r for r in read_jsonl(DATA_ROOT / "story/requests.jsonl")}[request_id]
    person = load_actors(DATA_ROOT)[request["actor_id"]]
    goal = request["text"]
    if request.get("cited_evidence"):
        goal += f"\nOffered evidence: {json.dumps(request['cited_evidence'])}"
    store = Store(folder / "state.db")
    row = ask(store, person, goal, strategy, make_client(Settings.from_env()))
    store.close()
    row = {"strategy": strategy, "request": request_id, **row}
    (folder / f"{request_id}.json").write_text(json.dumps(row, indent=2, ensure_ascii=False),
                                               encoding="utf-8")


def copy_database(source: Path, target: Path) -> None:
    with sqlite3.connect(source) as old, sqlite3.connect(target) as new:
        old.backup(new)


def run_strategy(strategy: str, again: bool) -> bool:
    """False when the model's quota ran out, so that nothing more is tried."""
    folder = OUT / f"{strategy}-{model_name()}"
    if again:
        shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True, exist_ok=True)
    if not (folder / "state.db").exists():
        store = Store(folder / "state.db")
        load_initial(store, DATA_ROOT)
        store.close()
    for request_id, arrivals in STEPS:
        done = folder / f"{request_id}.json"
        if done.exists():
            continue
        store = Store(folder / "state.db")
        deliver(store, arrivals)
        store.close()
        copy_database(folder / "state.db", folder / "before.db")
        print(f"{strategy}: {request_id} ...", flush=True)
        ran = subprocess.run([sys.executable, "-m", "evals.memory_eval", "--step", strategy,
                              request_id, str(folder)], cwd=PROJECT_ROOT)
        row = json.loads(done.read_text(encoding="utf-8")) if done.exists() else None
        model_failed = row and row["outcome"] == "failed" and any(
            e["type"] == "model_error" for e in row["trace"])
        if ran.returncode or model_failed:
            # Put the memory back as it was, so that a later run starts this request cleanly.
            copy_database(folder / "before.db", folder / "state.db")
            done.unlink(missing_ok=True)
            out_of_quota = row and any("per" in str(e.get("error", "")).lower() and "day" in
                                       str(e.get("error", "")).lower() for e in row["trace"]
                                       if e["type"] == "model_error")
            reasons = [e.get("error") for e in (row or {}).get("trace", [])
                       if e["type"] == "model_error"]
            if reasons:
                print("   model error:", " ".join(str(reasons[-1]).split())[:200], flush=True)
            print("   not finished. " + ("The daily quota ran out. " if out_of_quota else "")
                  + "Run the same command again to carry on.", flush=True)
            return not out_of_quota
        print(f"   {row['outcome']}, {row['model_calls']} model calls"
              f" (+{row['upkeep_calls']} for memory), {row['context_characters']} context "
              f"characters, leaks {row['leaks']}", flush=True)
    return True


def score(row: dict) -> dict:
    """The checklist counts for one saved request. No model calls."""
    request = row["request"]
    points = checks.POINTS[request]
    needed = checks.NEEDED.get(request, {})
    saved, block = row["saved_before"], row["context"]
    available = checks.found(needed, saved)
    kept = [n for n in checks.found(needed, block) if n in available]
    limits = checks.found(checks.QUALIFICATIONS, saved)
    hit = checks.found(points, row["answer"])
    return {
        **{k: v for k, v in row.items()
           if k not in ("goal", "context", "answer", "saved_facts", "saved_before", "trace",
                        "evidence_ids")},
        "points_met": len(hit), "points": len(points),
        "points_missed": "; ".join(sorted(set(points) - set(hit))),
        "needed_recalled": len(checks.found(needed, block)), "needed": len(needed),
        "needed_available": len(available), "needed_lost": len(available) - len(kept),
        "qualifications_available": len(limits),
        "qualifications_kept": len([q for q in checks.found(checks.QUALIFICATIONS, block)
                                    if q in limits]),
        "stale_in_context": checks.stale_lines(block) if request != "S01" else 0,
        "stale_in_answer": checks.stale_lines(row["answer"]) if request != "S01" else 0,
    }


def table() -> list[dict]:
    """Write one row per request, and one summary row per strategy and model."""
    rows = [score(json.loads(p.read_text(encoding="utf-8")))
            for p in sorted(OUT.glob("*/S*.json"))]
    if not rows:
        return []
    summary = []
    for key in sorted({(r["strategy"], r["model"]) for r in rows}):
        mine = [r for r in rows if (r["strategy"], r["model"]) == key]

        def total(name):
            return sum(r[name] for r in mine)

        summary.append({
            "strategy": key[0], "model": key[1], "requests": len(mine),
            "accuracy": f"{total('points_met')}/{total('points')}",
            "recall": f"{total('needed_recalled')}/{total('needed')}",
            "lost": f"{total('needed_lost')}/{total('needed_available')}",
            "qualifications": f"{total('qualifications_kept')}/{total('qualifications_available')}",
            "write_precision": f"{total('justified_writes')}/{total('writes')}",
            "repaired": f"{total('facts_repaired')}/{total('facts_needing_repair')}",
            "preserved": f"{total('facts_preserved')}/{total('facts_unaffected')}",
            "stale_context": total("stale_in_context"), "stale_answers": total("stale_in_answer"),
            "context_characters": total("context_characters"),
            "model_calls": total("model_calls"), "upkeep_calls": total("upkeep_calls"),
            "input_tokens": total("input_tokens"), "output_tokens": total("output_tokens"),
            "seconds": round(total("seconds"), 1), "leaks": total("leaks")})
    for name, data in (("requests.csv", rows), ("summary.csv", summary)):
        with (OUT / name).open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(data[0]))
            writer.writeheader()
            writer.writerows(data)
    return summary


def show_table() -> None:
    for row in table():
        print(f"{row['strategy']} ({row['model']}, {row['requests']} requests): accuracy "
              f"{row['accuracy']}, recall {row['recall']}, lost {row['lost']}, context "
              f"{row['context_characters']}, stale answers {row['stale_answers']}, calls "
              f"{row['model_calls']}+{row['upkeep_calls']}, leaks {row['leaks']}")
    print(f"Saved {OUT / 'summary.csv'} and requests.csv")


def finished_casefile() -> Path:
    folder = OUT / f"casefile-{model_name()}"
    if not (folder / "S02.json").exists():
        sys.exit("Run the case file strategy first: python -m evals.memory_eval casefile")
    return folder


def forget_check(value: str) -> None:
    """Delete the corrected date from a copy of the case file, then look from a new process."""
    folder = OUT / "forget"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    copy_database(finished_casefile() / "state.db", folder / "state.db")
    nisha = make_actor(load_actors(DATA_ROOT)["nisha"])
    store = Store(folder / "state.db")
    facts = store.records("memory")
    before = memory._forms(value)
    holding = [k for k, r in facts.items() if memory._mentions(json.dumps(r["value"]), before)]
    gone = memory.forget(store, nisha, "A", value)
    store.close()
    ran = subprocess.run([sys.executable, "-m", "evals.memory_eval", "--recall", str(folder), value],
                         cwd=PROJECT_ROOT, check=True, capture_output=True, text=True)
    after = json.loads(ran.stdout)
    report = {"value": value, "facts_removed": gone["facts"], "lines_removed": gone["lines"],
              "work_products_to_check": gone["check"],
              "strategies_still_showing_it": after["showing"],
              "saved_facts_still_holding_it": after["holding"],
              "other_facts_preserved": f"{sum(k in after['facts'] for k in facts if k not in holding)}"
                                       f"/{len(facts) - len(holding)}"}
    (folder / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


def recall_after_restart(folder: Path, value: str) -> None:
    store = Store(folder / "state.db")
    nisha = make_actor(load_actors(DATA_ROOT)["nisha"])
    showing = [s for s in memory.STRATEGIES if checks.shows_date(
        value, memory.context(store, nisha, "When was the payment made?", s)[0])]
    facts = store.records("memory")
    holding = [k for k, r in facts.items()
               if r["matter"] == "A" and checks.shows_date(value, json.dumps(r["value"]))]
    print(json.dumps({"showing": showing, "holding": holding, "facts": list(facts)}))


def transfer() -> None:
    """The same unfamiliar request on matter B, with and without the lessons learned on A."""
    source = finished_casefile()
    farah = load_actors(DATA_ROOT)["farah"]
    report = {}
    for name in ("with_lessons", "without_lessons"):
        folder = OUT / "transfer" / name
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        copy_database(source / "state.db", folder / "state.db")
        store = Store(folder / "state.db")
        learned = memory.pick_lessons(store)
        if not learned:
            sys.exit("The case file run produced no lesson, so there is nothing to transfer.")
        if name == "without_lessons":
            store.set_value("lessons", {})
            store.set_value("recipes", {})
        row = ask(store, farah, NEW_REQUEST, "casefile", make_client(Settings.from_env()))
        store.close()
        (folder / "report.json").write_text(json.dumps(row, indent=2, ensure_ascii=False),
                                            encoding="utf-8")
        report[name] = {k: row[k] for k in ("outcome", "lessons_given", "model_calls",
                                            "context_characters", "leaks")}
        report[name]["mistakes"] = list(memory.mistakes(row["trace"], row))
        report[name]["matter_a_details_in_answer"] = sum(
            t in row["answer"] for t in ("Aster", "Horizon", "CEDAR", "PO-2026-17"))
    report["lessons"] = list(learned.values())
    (OUT / "transfer" / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


def main(arguments: list[str]) -> None:
    if arguments[:1] == ["--step"]:
        one_request(arguments[1], arguments[2], Path(arguments[3]))
    elif arguments[:1] == ["--recall"]:
        recall_after_restart(Path(arguments[1]), arguments[2])
    elif arguments[:1] == ["table"]:
        show_table()
    elif arguments[:1] == ["forget"]:
        forget_check(arguments[1] if arguments[1:] else "30 March")
    elif arguments[:1] == ["transfer"]:
        transfer()
    else:
        again = "--again" in arguments
        chosen = [a for a in arguments if a != "--again"] or list(memory.STRATEGIES)
        if set(chosen) - set(memory.STRATEGIES):
            sys.exit(__doc__)
        OUT.mkdir(parents=True, exist_ok=True)
        for strategy in chosen:
            if not run_strategy(strategy, again):
                break
        show_table()


if __name__ == "__main__":
    main(sys.argv[1:])
