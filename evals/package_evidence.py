"""Collect the raw evidence of the runs into one ZIP to hand in.

    python -m evals.package_evidence                  writes evidence.zip

It takes every results folder (reports, traces, saved state, labels, tables), including
folders moved aside before a rerun, and the prompt the optimiser kept. It never takes
.env or the assignment data, and it stops if anything that looks like a key is inside.
No model requests.
"""
from __future__ import annotations

import os
import re
import sys
import zipfile
from pathlib import Path

from lcf.config import PROJECT_ROOT, load_env

KEY_SHAPES = re.compile(rb"AIza[0-9A-Za-z_\-]{30,}|AQ\.[0-9A-Za-z_\-]{30,}|"
                        rb"gsk_[0-9A-Za-z]{30,}|nvapi-[0-9A-Za-z_\-]{30,}")
SECRET_NAMES = ("GEMINI_API_KEY", "GROQ_API_KEY", "NVIDIA_API_KEY", "OLLAMA_API_KEY", "LCF_API_TOKEN")
LEFT_OUT = ("rate", ".env")  # rate limiter notes, and any environment file


def evidence_files(root: Path) -> list[Path]:
    folders = [p for p in sorted(root.glob("results*")) if p.is_dir()]
    found = [f for folder in folders for f in sorted(folder.rglob("*"))
             if f.is_file() and not f.name.startswith(LEFT_OUT)]
    automatic = root / "prompts/automatic.txt"
    return found + ([automatic] if automatic.exists() else [])


def holds_a_key(content: bytes, secrets: list[bytes]) -> bool:
    return bool(KEY_SHAPES.search(content)) or any(s in content for s in secrets)


def package(root: Path, out: Path) -> int:
    load_env(root / ".env")  # only to know which values must not appear
    secrets = [os.environ[n].encode() for n in SECRET_NAMES if len(os.environ.get(n, "")) >= 8]
    files = evidence_files(root)
    for path in files:
        if holds_a_key(path.read_bytes(), secrets):
            raise ValueError(f"{path.relative_to(root)} holds something that looks like a key")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, path.relative_to(root))
    return len(files)


if __name__ == "__main__":
    target = PROJECT_ROOT / "evidence.zip"
    try:
        count = package(PROJECT_ROOT, target)
    except ValueError as error:
        sys.exit(f"Nothing was written. {error}.")
    if not count:
        sys.exit("No saved results yet.")
    print(f"Saved {target} with {count} files")
