"""Task 2: run the same story requests under each memory strategy.

Usage: python -m evals.memory_eval                 all four strategies
       python -m evals.memory_eval casefile recent  only these
       LCF_MODEL=... python -m evals.memory_eval casefile   the second model configuration

Every request runs in its own process, so memory has to survive a real restart.
Answers are saved for you to judge; nothing here reads the evaluation files.
"""
import csv
import json
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

from lcf import memory
from lcf.config import DATA_ROOT, PROJECT_ROOT, Settings
from lcf.library import Library, read_jsonl
from lcf.llm import make_client
from lcf.orchestrate import run_system
from lcf.prompts import firm_system
from lcf.store import Store
from lcf.story import DOCUMENT_KIND, load_actors, load_initial, make_actor
from lcf.tools import MATTER_TOOLS, Tools

# Each step: request, then the documents that have arrived before it.
STEPS = (
    ("S01", []),
    ("S02", [("matter-a-response", "v2"), ("matter-a-meeting", "v2")]),
    ("S03", []),
    ("S09", [("matter-a-court-notice", "v1"), ("matter-a-informal-date", "v1"),
             ("matter-a-bank-update", "v1")]),
    ("S10", []),
)
# Markers planted in records that these two people must never see.
FORBIDDEN = {"meera": ["A-COUNSEL-739", "A-DRAFT-482"],
             "farah": ["A-COUNSEL-739", "A-DRAFT-482", "A-CEDAR-741"]}
OUT = PROJECT_ROOT / "results/memory"


def deliver(store: Store, wanted: list) -> None:
    documents = {(d["document_id"], d["version"]): d
                 for d in read_jsonl(DATA_ROOT / "story/documents.jsonl")}
    for key in wanted:
        doc = documents[key]
        kind = doc.get("kind") or DOCUMENT_KIND.get(doc["document_id"].split("-")[-1], "document")
        store.add_document(doc_id=doc["document_id"], version=doc["version"], text=doc["text"],
                           org=doc["org"], matter=doc["matter"], visibility=doc["visibility"],
                           kind=kind, supersedes=doc["supersedes"])


def one_request(strategy: str, request_id: str, folder: Path) -> None:
    request = {r["request_id"]: r for r in read_jsonl(DATA_ROOT / "story/requests.jsonl")}[request_id]
    person = load_actors(DATA_ROOT)[request["actor_id"]]
    actor, matter = make_actor(person), person["allowed_matters"][0]
    store = Store(folder / "state.db")
    goal = request["text"]
    if request.get("cited_evidence"):
        goal += f"\nOffered evidence: {json.dumps(request['cited_evidence'])}"

    block, stats = memory.context(store, actor, goal, strategy)
    current = [r for r in store.records("memory", actor).values()
               if not memory.outdated(store, actor, r["sources"])]
    old = [r for r in store.records("memory", actor).values()
           if memory.outdated(store, actor, r["sources"])]
    before = store.usage()
    tools = Tools(store, actor, available=MATTER_TOOLS, matter=matter,
                  max_calls=before["tool_calls"] + 40, library=Library(DATA_ROOT))
    tools.names = memory.tools_for(strategy, tools.names)
    store.set_value("result", None)
    store.set_value("carried_private", stats["private"])
    first, started = len(store.trace()), time.time()
    result = run_system("single", store, tools, make_client(Settings.from_env()),
                        run_id=str(uuid.uuid4()),
                        goal=f"{goal}\n\n{block}" if block else goal,
                        max_model_calls=before["model_calls"] + 20, deadline=started + 300,
                        system_prompt=firm_system(person["name"], person["role"]))
    memory.remember(store, actor, matter, goal, result, store.trace()[first:])
    after = store.usage()
    shown = block + result["answer"]
    row = {
        "strategy": strategy, "request": request_id, "person": actor.actor_id,
        "model": Settings.from_env().model, "outcome": result["outcome"],
        "context_characters": stats["characters"], "context_items": stats["items"],
        "left_out": stats["left_out"],
        "current_facts": len(current),
        "current_facts_in_context": sum(str(r["value"]) in block for r in current),
        "outdated_values_in_context": sum(str(r["value"]) in block for r in old),
        "leaks": sum(mark in shown for mark in FORBIDDEN.get(actor.actor_id, [])),
        "model_calls": after["model_calls"] - before["model_calls"],
        "input_tokens": (after["input_tokens"] or 0) - (before["input_tokens"] or 0),
        "output_tokens": (after["output_tokens"] or 0) - (before["output_tokens"] or 0),
        "seconds": round(time.time() - started, 1),
    }
    (folder / f"{request_id}.json").write_text(json.dumps(
        {**row, "goal": goal, "context": block, "answer": result["answer"],
         "saved_facts": {k: r["value"] for k, r in store.records("memory").items()}},
        indent=2), encoding="utf-8")
    store.close()


def run_strategy(strategy: str) -> list[dict]:
    folder = OUT / f"{strategy}-{Settings.from_env().model.split('/')[-1]}"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    store = Store(folder / "state.db")
    load_initial(store, DATA_ROOT)
    store.close()
    rows = []
    for request_id, arrivals in STEPS:
        store = Store(folder / "state.db")
        deliver(store, arrivals)
        store.close()
        print(f"{strategy}: {request_id} ...", flush=True)
        subprocess.run([sys.executable, "-m", "evals.memory_eval", "--step", strategy, request_id, str(folder)],
                       cwd=PROJECT_ROOT, check=True)
        row = json.loads((folder / f"{request_id}.json").read_text(encoding="utf-8"))
        rows.append({k: v for k, v in row.items()
                     if k not in ("goal", "context", "answer", "saved_facts")})
        print(f"   {row['outcome']}, {row['model_calls']} model calls, "
              f"{row['context_characters']} context characters, leaks {row['leaks']}", flush=True)
    return rows


if __name__ == "__main__":
    if sys.argv[1:2] == ["--step"]:
        one_request(sys.argv[2], sys.argv[3], Path(sys.argv[4]))
        sys.exit()
    chosen = sys.argv[1:] or list(memory.STRATEGIES)
    if set(chosen) - set(memory.STRATEGIES):
        sys.exit(__doc__)
    rows = [row for strategy in chosen for row in run_strategy(strategy)]
    name = f"memory-{'-'.join(chosen)}-{Settings.from_env().model.split('/')[-1]}.csv"
    with (OUT / name).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    print(f"Saved {OUT / name}")
