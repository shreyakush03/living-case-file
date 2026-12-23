"""Task 4: replay the story once per workflow and compare them.

    python -m evals.story_eval                 all three
    python -m evals.story_eval adaptive        one of them
"""
from __future__ import annotations

import csv
import sys

from lcf.config import DATA_ROOT, PROJECT_ROOT, Settings
from lcf.workflow import STRATEGIES, Story

OUT = PROJECT_ROOT / "results/workflow"


def main(wanted: list[str]) -> None:
    settings = Settings.from_env()
    rows = []
    for strategy in wanted:
        folder = OUT / f"{strategy}-{settings.model}".replace(":", "_")
        report = Story(strategy, DATA_ROOT, folder,
                       on_step=lambda text: print(text, flush=True)).run()
        row = {"strategy": strategy, "model": settings.model, "completed": report["completed"],
               "stopped": report["stopped"], **report["measures"]}
        row["initial_records_changed"] = " ".join(row["initial_records_changed"])
        rows.append(row)
        print(f"  {'finished' if report['completed'] else report['stopped']}")
        print(f"  recall {row['recall']}, precision {row['precision']}, "
              f"{row['model_calls']} model calls, reminders saved: old "
              f"{row['old_reminder_saved']}, new {row['new_reminder_saved']}, leaks {row['leaks']}")
        with open(OUT / f"workflow-{'-'.join(wanted)}-{settings.model}.csv".replace(":", "_"),
                  "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=rows[0])
            writer.writeheader()
            writer.writerows(rows)
        if "quota" in report["stopped"]:
            break
    print(f"Saved under {OUT}")


if __name__ == "__main__":
    chosen = sys.argv[1:] or list(STRATEGIES)
    if set(chosen) - set(STRATEGIES):
        sys.exit(f"Choose from: {', '.join(STRATEGIES)}")
    main(chosen)
