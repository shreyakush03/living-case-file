"""Run one investigation strategy on one research question.

Usage: python -m evals.research_run STRATEGY QUESTION [plain|metadata]
       python -m evals.research_run challenger R01
       python -m evals.research_run challenger R01 --resume     after a quota or network stop

Strategies: retrieve_verify, plan_execute, react, challenger.
Saved under results/investigations/. Nothing here reads the reference evidence.
"""
import json
import shutil
import sys

from lcf.config import DATA_ROOT, PROJECT_ROOT, Settings
from lcf.investigation.evidence import Retriever
from lcf.investigation.graphs import STRATEGIES, deadline, run
from lcf.investigation.nodes import Deps
from lcf.investigation.state import isolated_store, new_state
from lcf.library import PROFILES, Library, read_jsonl
from lcf.llm import make_client
from lcf.store import Store
from lcf.story import load_actors, load_initial, make_actor
from evals.memory_eval import deliver

OUT = PROJECT_ROOT / "results/investigations"
CHALLENGER = "kavya"


def question_text(item: dict, library: Library, store: Store, actor) -> str:
    lines = [item["question"], "", "Matter documents:"]
    for name in item["context_versions"]:
        document_id, version = name.split(":")
        doc = store.document(document_id, version)
        if doc and actor.can_read(doc):
            lines.append(f"--- {name} ---\n{doc['text']}")
    return "\n".join(lines)


def given_passages(item: dict, library: Library, retriever: Retriever) -> dict:
    """The starting leads the question supplies, the same for every strategy."""
    found = {}
    for document_id in item["seed_document_ids"]:
        hit = next((h for h in retriever.search(item["question"], limit=10)
                    if h["document_id"] == document_id), None)
        hit = hit or retriever.judgment(document_id)
        found[hit["evidence_id"]] = {**hit, "found_by": "seed"}
    if offered := item.get("offered_passage"):
        hit = retriever.judgment(offered["document_id"], offered["start"], offered["end"],
                                 found_by="offered")
        found[hit["evidence_id"]] = hit
    return found


def run_one(strategy: str, item: dict, profile: str, library: Library, client, *,
            folder, budget=None, resume=False, answer=None, human_review=False,
            on_step=None) -> dict:
    people = load_actors(DATA_ROOT)
    actor = make_actor(people[item["actor_id"]])
    matter = people[item["actor_id"]]["allowed_matters"][0]
    investigation_id = folder.name
    if resume or answer is not None:
        store = Store(folder / "state.db")
    else:
        shutil.rmtree(folder, ignore_errors=True)
        store = isolated_store(folder)
        load_initial(store, DATA_ROOT)
        deliver(store, [("matter-a-response", "v2"), ("matter-a-meeting", "v2")])
    retriever = Retriever(library, store, actor, profile)
    state = new_state(question_text(item, library, store, actor), actor=actor, matter=matter,
                      strategy=strategy, profile=profile, budget=budget,
                      investigation_id=investigation_id)
    state["evidence"] = given_passages(item, library, retriever)
    if "offered_passage" in item:
        offered = item["offered_passage"]
        state["question"] += (f"\n\nSomeone offers {offered['document_id']} at "
                              f"{offered['start']} as support. Test it.")
    deps = Deps(store, retriever, client, deadline(),
                challenger=Retriever(library, store, make_actor(people[CHALLENGER]), profile),
                human_review=human_review, on_step=on_step)
    result = run(strategy, state, deps, folder, answer=answer)
    result["usage"] = store.usage()
    (folder / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    store.close()
    return result


def show(result: dict, library: Library) -> None:
    state = result["state"]
    report = state.get("report") or {}
    print(f"\nStatus: {result['status']}  {result.get('error', '')[:200]}")
    print("Issues:", "; ".join(i["text"] for i in state.get("issues", [])) or "not listed")
    for claim in state.get("claims", []):
        judgment = library.judgments.get(claim.get("document_id"), {})
        name = judgment.get("title", claim.get("document_id"))
        print(f"  [{(claim.get('status') or 'unchecked').upper()}] {claim['claim']} ({name})")
    if report:
        for note in report.get("set_aside", []):
            print("Set aside:", note)
        print("Conclusion:", report.get("conclusion"))
        print("Stopped because:", report.get("stop_reason"))
    usage = result["usage"]
    print(f"Model requests: {usage['model_calls']}, tokens in/out: "
          f"{usage['input_tokens']}/{usage['output_tokens']}")


def main(given: list[str]) -> None:
    resume = "--resume" in given
    given = [g for g in given if g != "--resume"]
    questions = {q["question_id"]: q for q in read_jsonl(DATA_ROOT / "research/questions.jsonl")}
    profile = given[2] if len(given) == 3 else "plain"
    if (len(given) not in (2, 3) or given[0] not in STRATEGIES or given[1] not in questions
            or profile not in PROFILES):
        sys.exit(__doc__)
    library = Library(DATA_ROOT)
    folder = OUT / f"{given[1]}-{given[0]}-{profile}"
    result = run_one(given[0], questions[given[1]], profile, library,
                     make_client(Settings.from_env()), folder=folder, resume=resume,
                     on_step=lambda text: print("  " + text, flush=True))
    show(result, library)
    print(f"Saved to {folder / 'result.json'}")


if __name__ == "__main__":
    main(sys.argv[1:])
