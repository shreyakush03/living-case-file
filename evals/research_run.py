"""Run one investigation strategy on one research question.

Usage: python -m evals.research_run STRATEGY QUESTION [plain|metadata]
       python -m evals.research_run challenger R01
       python -m evals.research_run challenger R01 --resume     after a quota or network stop

Strategies: retrieve_verify, plan_execute, react, challenger.
Saved under results/investigations/. Nothing here reads the reference evidence.
"""
import sys

from lcf.config import DATA_ROOT, PROJECT_ROOT, Settings
from lcf.investigation.graphs import STRATEGIES
from lcf.investigation.runner import run_one
from lcf.library import PROFILES, Library, read_jsonl
from lcf.llm import make_client

OUT = PROJECT_ROOT / "results/investigations"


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
