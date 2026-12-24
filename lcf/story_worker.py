"""One story turn in its own process, so a restart is a real restart.

Run: python -m lcf.story_worker STATE_FOLDER
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from .agent import run_agent
from .config import DATA_ROOT, Settings
from .harness import Harness
from .library import Library
from .llm import LLMError, make_client
from .policy import Actor
from .prompts import firm_system
from .store import Store
from .tools import MATTER_TOOLS, Tools


def main(folder: Path, client=None, library=None) -> None:
    turn = json.loads((folder / "turn.json").read_text(encoding="utf-8"))
    store = Store(folder / "state.db")
    actor = Actor.from_dict(turn["actor"])
    if client is None:
        try:
            settings = Settings.from_env()
            client = make_client(settings)
            library = Library(DATA_ROOT)
        except LLMError as error:
            sys.exit(str(error))
    tools = Tools(store, actor, available=MATTER_TOOLS, matter=turn["matter"],
                  max_calls=turn["tool_limit"],
                  harness=Harness(folder / "harness.json", store), library=library,
                  changes=True)
    run_agent(store, tools, client, run_id=turn["run_id"], goal=turn["goal"],
              max_model_calls=turn["model_limit"], deadline=turn["deadline"],
              system=firm_system(turn["name"], turn["role"]))
    store.close()


if __name__ == "__main__":
    main(Path(sys.argv[1]))
