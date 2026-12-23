"""Saved progress. LangGraph writes the state after every step, under the investigation ID."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver


def open_checkpointer(folder: Path | str) -> SqliteSaver:
    Path(folder).mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(Path(folder) / "checkpoints.db"), check_same_thread=False)
    return SqliteSaver(connection)


def thread(investigation_id: str) -> dict:
    """The LangGraph config that names one investigation."""
    return {"configurable": {"thread_id": investigation_id}}
