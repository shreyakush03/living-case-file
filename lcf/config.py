"""Settings come from environment variables or a local .env file."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_ROOT = Path(os.environ.get("LCF_DATA", PROJECT_ROOT / "VAIDH_Agentic_AI_Data_230"))


_from_file: set[str] = set()


def load_env(path: Path = PROJECT_ROOT / ".env") -> None:
    """Read KEY=VALUE lines. Variables already set in the shell win.

    Values that came from the file are read again each time, so editing .env
    takes effect on the next request without restarting the app.
    """
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            key = key.strip()
            if key in _from_file or key not in os.environ:
                os.environ[key] = value.strip().strip("\"'")
                _from_file.add(key)


@dataclass(frozen=True)
class Settings:
    provider: str
    model: str
    temperature: float | None
    num_ctx: int
    ollama_url: str

    @classmethod
    def from_env(cls) -> "Settings":
        load_env()
        provider = os.environ.get("LCF_PROVIDER", "gemini").lower()
        default_model = {"gemini": "gemini-3.5-flash-lite",
                         "groq": "openai/gpt-oss-120b",
                         "nvidia": "nvidia/nemotron-3.5-super-vl-120b-a12b"}.get(provider, "qwen3.5:4b")
        temperature = os.environ.get("LCF_TEMPERATURE")
        return cls(
            provider=provider,
            model=os.environ.get("LCF_MODEL") or default_model,
            temperature=float(temperature) if temperature else None,
            num_ctx=int(os.environ.get("LCF_NUM_CTX", "16384")),
            ollama_url=os.environ.get("OLLAMA_URL", "http://localhost:11434"),
        )


def allowed(seconds: float) -> float:
    """The time limit for a piece of work. A model on this computer gets ten times as long."""
    load_env()
    local = os.environ.get("LCF_PROVIDER", "gemini").lower() == "ollama"
    return seconds * float(os.environ.get("LCF_TIME_SCALE") or (10 if local else 1))


def model_folder(model: str) -> str:
    """The model's name as a folder. Windows allows no colon, as in qwen3.5:4b."""
    return model.replace(":", "_").replace("/", "_")
