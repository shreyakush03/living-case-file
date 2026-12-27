"""Makes the ZIP to upload to Kaggle: the code and the assignment data, and nothing private.

    python kaggle_run/build.py      writes kaggle_upload.zip

.env, saved results and documents are left out. It stops if anything looks like a key.
"""
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from evals.package_evidence import holds_a_key  # noqa: E402

FOLDERS = ("lcf", "evals", "tests", "prompts", "stress", "kaggle_run", "VAIDH_Agentic_AI_Data_230")
SCRIPTS = ("baseline.py", "proposed.py")  # Task 5 starts these


def main() -> None:
    import os

    from evals.package_evidence import SECRET_NAMES
    from lcf.config import load_env
    load_env()  # only to know which values must not appear
    secrets = [os.environ[n].encode() for n in SECRET_NAMES if len(os.environ.get(n, "")) >= 8]
    files = [p for folder in FOLDERS for p in sorted((ROOT / folder).rglob("*"))
             if p.is_file() and "__pycache__" not in p.parts and not p.name.startswith(".env")]
    files += [ROOT / name for name in SCRIPTS]
    for path in files:
        if holds_a_key(path.read_bytes(), secrets):
            sys.exit(f"Nothing was written. {path.relative_to(ROOT)} looks like it holds a key.")
    target = ROOT / "kaggle_upload.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, Path("living-case-file") / path.relative_to(ROOT))
    print(f"Saved {target}: {len(files)} files, {target.stat().st_size / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
