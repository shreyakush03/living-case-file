"""How the app talks to the engine and to n8n. Both must be on this computer."""
from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from lcf.config import load_env

API = "http://127.0.0.1:8000"
N8N = "http://127.0.0.1:5678"


class EngineError(Exception):
    """The message is safe to show."""


def _send(method: str, url: str, body=None, timeout: float = 15):
    load_env()
    request = urllib.request.Request(
        url, method=method, data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json",
                 "X-API-Token": os.environ.get("LCF_API_TOKEN", "")})
    with urllib.request.urlopen(request, timeout=timeout) as answer:
        return json.loads(answer.read() or b"null")


def call(method: str, path: str, body=None, **query):
    url = API + path + (f"?{urllib.parse.urlencode(query)}" if query else "")
    try:
        return _send(method, url, body)
    except urllib.error.HTTPError as error:
        try:
            detail = json.loads(error.read()).get("detail", "")
        except ValueError:
            detail = ""
        if isinstance(detail, list):
            detail = "; ".join(str(d.get("msg", "")) for d in detail)
        raise EngineError(detail or f"The engine answered {error.code}") from error
    except (OSError, ValueError) as error:
        raise EngineError("The engine is not running") from error


def alive(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=1):
            return True
    except (OSError, ValueError):
        return False


def engine_running() -> bool:
    return alive(API + "/health")


def engine_model() -> str:
    """The model the engine uses. Its window may hold other settings than this one."""
    try:
        return _send("GET", API + "/health", timeout=2).get("model") or "an unknown model"
    except (OSError, ValueError):
        return "an unknown model"


def n8n_running() -> bool:
    return alive(N8N + "/healthz")


def start(body: dict, through_n8n: bool) -> tuple[str, str]:
    """Start an investigation. Returns (its ID, how it was started).

    n8n answers only when the investigation has ended, so the request waits in the
    background while we look for the run by its request_key. If n8n does not start it,
    the engine is asked directly with the same key, which can never start a second run.
    """
    if through_n8n:
        def ask():
            try:
                _send("POST", N8N + "/webhook/research", body, timeout=900)
            except (OSError, ValueError):
                pass  # the engine is asked directly below

        threading.Thread(target=ask, daemon=True).start()
        for _ in range(20):
            time.sleep(0.5)
            for run in call("GET", "/investigations", actor_id=body["actor_id"])["investigations"]:
                if run["request_key"] == body["request_key"]:
                    return run["investigation_id"], "through n8n"
    return call("POST", "/investigations", body)["investigation_id"], "directly in the engine"
