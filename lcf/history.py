"""A running record of every orchestration run. Rows are only ever added.

Only numbers and names are kept, never a question or an answer, so the record
holds nothing private.
"""
from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path

COLUMNS = ("run_at", "source", "case", "pattern", "model", "person", "outcome", "checks_passed",
           "checks", "failed_checks", "agents", "model_calls", "tool_calls",
           "repeated_tool_calls", "input_tokens", "output_tokens", "seconds")


def add(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    now = datetime.now().isoformat(timespec="seconds")
    with path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, extrasaction="ignore", restval="")
        if new:
            writer.writeheader()
        writer.writerows({"run_at": now, **row} for row in rows)


def read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))
