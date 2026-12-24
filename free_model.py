"""Set the project to use a free model.

    python free_model.py local      a model on this computer, through Ollama. No daily limit
    python free_model.py gemini     Gemini's free tier. 500 requests a day
    python free_model.py groq       Groq's free tier. Needs GROQ_API_KEY in .env; good for trying
                                    single cases, too small a daily limit for the experiments
    python free_model.py nvidia     NVIDIA's free trial. Needs NVIDIA_API_KEY in .env
    python free_model.py local MODEL    another Ollama model, for example qwen3.5:2b

Only the lines naming the model in .env are changed. Keys are never shown or changed.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

ENV = Path(__file__).resolve().parent / ".env"
OLLAMA = "http://localhost:11434"
CHOICES = {"local": ("ollama", "qwen3.5:4b"), "gemini": ("gemini", "gemini-3.5-flash-lite"),
           "groq": ("groq", "openai/gpt-oss-120b"),
           "nvidia": ("nvidia", "nvidia/nemotron-3.5-super-vl-120b-a12b")}
MANAGED = ("LCF_PROVIDER", "LCF_MODEL", "OLLAMA_URL", "LCF_QUICK_MODEL")


def with_settings(text: str, provider: str, model: str) -> str:
    """The .env text with its model settings replaced and every other line kept."""
    kept = [line for line in text.splitlines()
            if line.split("=", 1)[0].strip() not in MANAGED]
    return "\n".join([f"LCF_PROVIDER={provider}", f"LCF_MODEL={model}", *kept]) + "\n"


def write_env(path: Path, provider: str, model: str) -> None:
    text = path.read_text(encoding="utf-8-sig") if path.exists() else ""
    temporary = path.with_name(".env.new")
    temporary.write_text(with_settings(text, provider, model), encoding="utf-8")
    os.replace(temporary, path)


def has_key(path: Path, name: str) -> bool:
    """Whether .env or this window gives the key a value. The value is never shown."""
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.exists() else []
    return bool(os.environ.get(name)) or any(
        key.strip() == name and value.strip().strip("\"'")
        for key, _, value in (line.partition("=") for line in lines))


def installed_models() -> list[str] | None:
    """The models Ollama has, or None if it is not running."""
    try:
        with urllib.request.urlopen(f"{OLLAMA}/api/tags", timeout=5) as answer:
            return [m["name"] for m in json.loads(answer.read()).get("models", [])]
    except (OSError, ValueError):
        return None


def prepare_local(model: str) -> None:
    models = installed_models()
    if models is None:
        sys.exit("Ollama is not running. Install it from https://ollama.com/download, open it, "
                 "then run this again. Nothing was changed.")
    if model in models or f"{model}:latest" in models:
        return
    program = shutil.which("ollama")
    if not program:
        sys.exit(f"Run this, then try again: ollama pull {model}")
    print(f"Downloading {model}. This happens once and can take a while.", flush=True)
    if subprocess.run([program, "pull", model]).returncode:
        sys.exit(f"{model} could not be downloaded. Nothing was changed.")


def main(arguments: list[str]) -> None:
    if not arguments or arguments[0] not in CHOICES:
        sys.exit(__doc__)
    provider, model = CHOICES[arguments[0]]
    model = arguments[1] if len(arguments) > 1 else model
    if arguments[0] == "local":
        prepare_local(model)
    key = {"groq": "GROQ_API_KEY", "nvidia": "NVIDIA_API_KEY"}.get(provider)
    if key and not has_key(ENV, key):
        sys.exit(f"Add your key to .env first, as a line {key}=... Nothing was changed.")
    write_env(ENV, provider, model)
    print(f"The project now uses {model}. Restart the API and the app if they are open.")
    if held := [name for name in MANAGED if name in os.environ]:
        print(f"This window has its own {', '.join(held)}, which would win over .env. "
              "Close it and use a new window.")
    if arguments[0] != "gemini":
        print("Trying the model now.", flush=True)
        for name in MANAGED:
            os.environ.pop(name, None)
        subprocess.run([sys.executable, "-X", "utf8", str(ENV.parent / "check_model.py")])


if __name__ == "__main__":
    main(sys.argv[1:])
