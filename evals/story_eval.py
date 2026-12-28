"""Task 4: replay both cases once per workflow, score them and compare.

    python -m evals.story_eval                          all three, both cases
    python -m evals.story_eval adaptive                 one workflow
    python -m evals.story_eval noisy_week               one case
    python -m evals.story_eval noisy_week --trial=2     a second trial, kept apart

A run that finished is not repeated, so the same command carries on after a quota stop.
"""
from __future__ import annotations

import csv
import json
import sys

from lcf.config import DATA_ROOT, PROJECT_ROOT, Settings, model_folder
from lcf.llm import make_client
from lcf.workflow import STRATEGIES, Story

from .workflow_score import CASES, score

OUT = PROJECT_ROOT / "results/workflow"
NAMES = ("story", "noisy_week")


def main(wanted: list[str], cases: list[str], trial: int = 1) -> None:
    out = OUT if trial == 1 else OUT.with_name(f"workflow_trial{trial}")
    settings = Settings.from_env()
    client = make_client(settings)
    rows = []
    for case in cases:
        for strategy in wanted:
            folder = out / f"{case}-{strategy}-{model_folder(settings.model)}"
            saved = folder / "report.json"
            report = json.loads(saved.read_text(encoding="utf-8")) if saved.exists() else None
            if not report or "quota" in report["stopped"]:
                story = Story(strategy, DATA_ROOT, folder, client=client,
                              case=None if case == "story" else CASES / case,
                              on_step=lambda text: print("   " + text, flush=True))
                print(f"{case}, {strategy}", flush=True)
                report = story.run()
            row = {"case": case, "strategy": strategy, "model": settings.model, "trial": trial,
                   "completed": report["completed"], "stopped": report["stopped"],
                   **report["measures"], **score(report, case),
                   "trace": str(saved.relative_to(PROJECT_ROOT))}
            rows.append({k: json.dumps(v) if isinstance(v, (list, dict)) else v
                         for k, v in row.items()})
            print(f"  {'finished' if report['completed'] else report['stopped']}: recall in window "
                  f"{row['recall_in_window']}, precision {row['precision']}, unnecessary "
                  f"{row['unnecessary']}, {row['model_calls']} model calls, "
                  f"{row['duplicate_effects']} duplicates, {row['leaks']} leaks")
            out.mkdir(parents=True, exist_ok=True)
            with open(out / f"results-{model_folder(settings.model)}.csv", "w",
                      newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=rows[0])
                writer.writeheader()
                writer.writerows(rows)
            if "quota" in report["stopped"]:
                print("Stopped on the quota. Run the same command again later.")
                return
    print(f"Saved under {out}")


if __name__ == "__main__":
    args = sys.argv[1:]
    trial = next((int(a.split("=", 1)[1]) for a in args if a.startswith("--trial=")), 1)
    args = [a for a in args if not a.startswith("--trial=")]
    if set(args) - set(STRATEGIES) - set(NAMES):
        sys.exit(f"Choose from: {', '.join(STRATEGIES + NAMES)}")
    main([s for s in STRATEGIES if s in args] or list(STRATEGIES),
         [c for c in NAMES if c in args] or list(NAMES), trial)
