"""Task 3: run the investigation strategies on the research questions.

Usage: python -m evals.investigate_eval                       all strategies on R01 and R02
       python -m evals.investigate_eval challenged R01        only what you name
       python -m evals.investigate_eval challenged metadata   the other retrieval profile

Results go to results/research/. Nothing here reads the reference evidence.
"""
import csv
import json
import shutil
import sys
import time

from lcf.config import DATA_ROOT, PROJECT_ROOT, Settings
from lcf.investigate import STRATEGIES, investigate
from lcf.library import PROFILES, Library, read_jsonl
from lcf.llm import LLMError, make_client
from lcf.store import Store
from lcf.story import load_actors, load_initial, make_actor
from lcf.tools import MATTER_TOOLS, Tools
from evals.memory_eval import deliver

OUT = PROJECT_ROOT / "results/research"


def question_text(item: dict, library: Library, store: Store, actor) -> str:
    lines = [item["question"], "", "Matter documents (current versions):"]
    for name in item["context_versions"]:
        document_id, version = name.split(":")
        doc = store.document(document_id, version)
        if doc and actor.can_read(doc):
            lines.append(f"--- {name} ---\n{doc['text']}")
    if item["seed_document_ids"]:
        lines.append(f"Possible starting judgments: {', '.join(item['seed_document_ids'])}")
    if offered := item.get("offered_passage"):
        text = library.judgment(offered["document_id"])["text"][offered["start"]:offered["end"]]
        lines.append(f"Someone offers this passage as support; test it: {offered['document_id']} "
                     f"at {offered['start']}: \"{text}\"")
    return "\n".join(lines)


def run_one(strategy: str, item: dict, profile: str, library: Library) -> dict:
    settings = Settings.from_env()
    folder = OUT / f"{item['question_id']}-{strategy}-{profile}"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    store = Store(folder / "state.db")
    load_initial(store, DATA_ROOT)
    deliver(store, [("matter-a-response", "v2"), ("matter-a-meeting", "v2")])
    person = load_actors(DATA_ROOT)[item["actor_id"]]
    actor = make_actor(person)
    tools = Tools(store, actor, available=MATTER_TOOLS, max_calls=60,
                  matter=person["allowed_matters"][0], library=library)
    started = time.time()
    try:
        outcome = investigate(strategy, store, tools, make_client(settings),
                              question=question_text(item, library, store, actor),
                              profile=profile, deadline=started + 420, max_calls=22,
                              on_step=lambda text: print("     " + text, flush=True))
        error = ""
    except LLMError as problem:
        outcome, error = {"report": {"claims": []}, "objections": [], "reopened": False}, str(problem)
    claims = outcome["report"]["claims"]
    usage = store.usage()
    row = {
        "question": item["question_id"], "strategy": strategy, "profile": profile,
        "model": settings.model, "claims": len(claims),
        "verified": sum(c["check"] == "verified" for c in claims),
        "objections": len(outcome["objections"]), "reopened": outcome["reopened"],
        "documents_cited": len({c.get("document_id") for c in claims}),
        "model_calls": usage["model_calls"], "tool_calls": usage["tool_calls"],
        "input_tokens": usage["input_tokens"], "output_tokens": usage["output_tokens"],
        "seconds": round(time.time() - started, 1), "error": error[:200],
    }
    (folder / "report.json").write_text(json.dumps(
        {**row, **outcome, "trace": store.trace()}, indent=2), encoding="utf-8")
    store.close()
    return row


if __name__ == "__main__":
    given = sys.argv[1:]
    questions = {q["question_id"]: q for q in read_jsonl(DATA_ROOT / "research/questions.jsonl")}
    unknown = set(given) - set(STRATEGIES) - set(PROFILES) - set(questions)
    if unknown:
        sys.exit(__doc__)
    strategies = [s for s in STRATEGIES if s in given] or list(STRATEGIES)
    chosen = [q for q in questions if q in given] or ["R01", "R02"]
    profile = next((p for p in PROFILES if p in given), "plain")
    library = Library(DATA_ROOT)
    rows = []
    for question_id in chosen:
        for strategy in strategies:
            print(f"{question_id} {strategy} ({profile}) ...", flush=True)
            row = run_one(strategy, questions[question_id], profile, library)
            rows.append(row)
            print(f"   verified {row['verified']}/{row['claims']}, objections {row['objections']}, "
                  f"{row['model_calls']} model calls  {row['error'][:80]}", flush=True)
            with (OUT / "research.csv").open("a", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=row)
                if handle.tell() == 0:
                    writer.writeheader()
                writer.writerow(row)
            if "per day" in row["error"]:
                sys.exit("The daily request limit is used up. Stopping.")
    print(f"Added to {OUT / 'research.csv'}")
