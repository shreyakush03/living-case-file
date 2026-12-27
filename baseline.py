"""Benchmark adapter for the single-agent baseline.

Usage: python baseline.py CASE.json    (prints one JSON result)
"""
import json
import os
import sys
from pathlib import Path

from lcf.benchmark import run_case

if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    os.environ["LCF_CHECKED_SUBMIT"] = "0"  # the proposed system's checks are not the baseline's
    print(json.dumps(run_case(Path(sys.argv[1]).resolve(), system="baseline")))
