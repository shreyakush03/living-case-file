"""Benchmark adapter for the proposed system.

Usage: python proposed.py CASE.json    (prints one JSON result)

One agent with the instructions the optimiser kept (prompts/automatic.txt), and a last
step in code that will not let it claim success for an action that was never saved.
"""
import json
import os
import sys
from pathlib import Path

from lcf.benchmark import run_case

if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    kept = Path(__file__).resolve().parent / "prompts/automatic.txt"
    if kept.exists():
        os.environ.setdefault("LCF_PROMPT_FILE", str(kept))
    os.environ["LCF_CONFIRM"] = "1"
    os.environ["LCF_CHECKED_SUBMIT"] = "1"
    print(json.dumps(run_case(Path(sys.argv[1]).resolve(), system="proposed")))
