"""Benchmark adapter for the improved system: the proposed one plus a check of the result's form.

Usage: python improved.py CASE.json    (prints one JSON result)

Written on 27 December after reading the failures of the other two, so its scores on the
common cases are an "after" result and not a fair contest with them. If a result uses unknown
field names, cites a document that was not opened, or has a status that does not fit its
facts, code sends it back once. The code names the problem, never the answer.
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
    os.environ["LCF_FORM_CHECKS"] = "1"
    print(json.dumps(run_case(Path(sys.argv[1]).resolve(), system="improved")))
