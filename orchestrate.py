"""Benchmark adapter for the other ways of organising the work (Task 1).

Usage: python orchestrate.py PATTERN CASE.json
PATTERN: single, sequential, parallel, router, evaluator, hierarchical or orchestrator
"""
import json
import os
import sys
from pathlib import Path

from lcf.benchmark import run_case
from lcf.orchestrate import OLD_NAMES, SYSTEMS

if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in (*SYSTEMS, *OLD_NAMES):
        sys.exit(__doc__)
    os.environ["LCF_SYSTEM"] = sys.argv[1]
    print(json.dumps(run_case(Path(sys.argv[2]).resolve(), system=sys.argv[1])))
