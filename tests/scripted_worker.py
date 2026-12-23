"""A worker whose model replies are scripted, for testing the machinery only.

It proves nothing about how well a real model does.
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lcf.llm import Reply
from lcf.worker import main


class ScriptedClient:
    model = "scripted-test"

    def __init__(self, script: dict, run_id: str, folder: Path):
        self.turns = script[run_id]
        self.position = folder / f"{run_id}.position"

    def generate(self, **request) -> Reply:
        turn = int(self.position.read_text()) if self.position.exists() else 0
        self.position.write_text(str(turn + 1))
        calls = [{"id": f"{turn}-{i}", "name": name, "args": args}
                 for i, (name, args) in enumerate(self.turns[turn])]
        return Reply("", calls, None, 10, 5)


if __name__ == "__main__":
    folder, run_id = Path(sys.argv[1]), sys.argv[2]
    main(folder, run_id, ScriptedClient(json.loads(os.environ["LCF_TEST_SCRIPT"]), run_id, folder))
