"""Ask a real model questions that no part of the code was written for.

    python -m evals.unseen_questions                  the four below
    python -m evals.unseen_questions "Your question"  your own

Prints how each one was handled, so you can see whether the searches follow the question.
It uses model requests. Results go to results/unseen/.
"""
from __future__ import annotations

import sys

from lcf.config import DATA_ROOT, PROJECT_ROOT, Settings
from lcf.investigation.runner import run_one
from lcf.library import Library
from lcf.llm import make_client

QUESTIONS = [
    "What compensation can a road accident victim who lost an arm claim?",
    "Can a tenant be evicted because the landlord needs the house himself?",
    "What is the progress on this matter so far?",
    "What is a good recipe for vegetable biryani?",
]


def main(questions: list[str]) -> None:
    library, client = Library(DATA_ROOT), make_client(Settings.from_env())
    for number, question in enumerate(questions, 1):
        print(f"\n=== {question}", flush=True)
        folder = PROJECT_ROOT / "results/unseen" / f"q{number}"
        result = run_one("auto", {"question": question, "actor_id": "nisha", "matter_id": "A"},
                         "plain", library, client, folder=folder,
                         budget={"model_calls": 20, "searches": 8, "rounds": 1},
                         on_step=lambda text: print("  " + text, flush=True))
        state = result["state"]
        for step in state.get("history", []):
            if step.get("did"):
                print(f"  did: {step['did']}")
        report = state.get("report") or {}
        print(f"  status: {result['status']} {result.get('error', '')[:200]}")
        print(f"  answer: {report.get('conclusion', 'none yet')}")
        for claim in state.get("claims", []):
            print(f"  [{claim.get('status')}] {claim.get('document_id')}: {claim.get('claim')}")


if __name__ == "__main__":
    main(sys.argv[1:] or QUESTIONS)
