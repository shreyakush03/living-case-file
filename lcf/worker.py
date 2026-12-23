"""One agent worker process. The supervisor starts a new one after every restart.

Run: python -m lcf.worker STATE_FOLDER RUN_ID
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from .agent import SESSION_GOAL
from .config import Settings
from .harness import Harness
from .llm import LLMError, make_client, make_quick_client
from .orchestrate import run_system
from .policy import Actor
from .store import Store
from .tools import Tools


def main(folder: Path, run_id: str, client=None) -> None:
    run = json.loads((folder / "run.json").read_text(encoding="utf-8"))
    store = Store(folder / "state.db")
    actor = Actor.from_dict(store.get_value("actor"))
    session = store.get_value("sessions", {}).get(run_id)
    harness = Harness(folder / "harness.json", store)
    available = ["read_memory", "write_memory"] if session else run["available_tools"]
    tools = Tools(store, actor, available=available, max_calls=run["max_tool_calls"],
                  matter=run["matter"], harness=None if session else harness)
    quick = None
    if client is None:
        try:
            quick = make_quick_client(Settings.from_env())
            client = make_client(Settings.from_env())
        except LLMError as error:
            sys.exit(str(error))
    # Earlier sessions only save notes, so they always use the single agent.
    system = "single" if session else os.environ.get("LCF_SYSTEM", "single")
    # The prompt experiment swaps the instructions. Permissions stay in the tools.
    prompt = os.environ.get("LCF_PROMPT_FILE")
    extra = {"system_prompt": Path(prompt).read_text(encoding="utf-8")} if prompt else {}
    run_system(system, store, tools, client, run_id=run_id, quick_client=quick, **extra,
              goal=SESSION_GOAL.format(text=session) if session else run["goal"],
              max_model_calls=run["max_model_calls"], deadline=run["deadline"])
    store.close()


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
