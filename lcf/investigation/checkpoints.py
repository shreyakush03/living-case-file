"""Saved progress. LangGraph writes the state after every step, under the investigation ID."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver


def open_checkpointer(folder: Path | str) -> SqliteSaver:
    Path(folder).mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(Path(folder) / "checkpoints.db"), check_same_thread=False)
    return SqliteSaver(connection)


def saved_state(folder: Path | str, investigation_id: str) -> dict:
    """The state after the last finished step, while a run is going or after it stopped."""
    if not (Path(folder) / "checkpoints.db").exists():
        return {}
    saver = open_checkpointer(folder)
    try:
        saved = saver.get_tuple(thread(investigation_id))
        state = dict(saved.checkpoint["channel_values"]) if saved else {}
        if state.get("strategy") == "auto" and not state.get("report"):
            # The part it chose keeps its own checkpoints until it ends.
            row = saver.conn.execute(
                "SELECT checkpoint_ns FROM checkpoints WHERE thread_id=? AND checkpoint_ns "
                "NOT LIKE '%|%' AND (checkpoint_ns LIKE 'research:%' OR checkpoint_ns LIKE "
                "'contested:%') ORDER BY checkpoint_id DESC LIMIT 1", (investigation_id,)).fetchone()
            inner = saver.get_tuple({"configurable": {"thread_id": investigation_id,
                                                      "checkpoint_ns": row[0]}}) if row else None
            state.update(inner.checkpoint["channel_values"] if inner else {})
        return state
    finally:
        saver.conn.close()


def thread(investigation_id: str) -> dict:
    """The LangGraph config that names one investigation."""
    return {"configurable": {"thread_id": investigation_id}}
