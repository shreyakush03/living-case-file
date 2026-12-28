"""One small interface over Gemini (free API) and Ollama (local model).

Messages are kept in a neutral form:
  {"role": "user", "text": ...}
  {"role": "assistant", "text": ..., "tool_calls": [{"id", "name", "args"}], "raw": ...}
  {"role": "tool", "id": ..., "name": ..., "result": {...}}
"""
from __future__ import annotations

import json
import re
import os
import time
import threading
import urllib.error
import urllib.request
from pathlib import Path
from dataclasses import dataclass, field, replace

from .config import PROJECT_ROOT, Settings

RETRY_STATUS = {429, 500, 502, 503, 504}


class LLMError(RuntimeError):
    def __init__(self, message: str, retry: bool = False):
        super().__init__(message)
        self.retry = retry


@dataclass
class Reply:
    text: str
    tool_calls: list[dict] = field(default_factory=list)
    raw: dict | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None


def http_error(code: int, body: str) -> "LLMError":
    """The body is shortened, so a daily quota is marked first: its name can come late."""
    daily = " Daily quota (per day)." if code == 429 and re.search(r"per ?day", body, re.I) else ""
    return LLMError(f"HTTP {code}:{daily} {body[:500]}", code in RETRY_STATUS)


def post_json(url: str, body: dict, headers: dict, timeout: float) -> dict:
    request = urllib.request.Request(
        url, data=json.dumps(body).encode(), method="POST",
        headers={"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as error:
        raise http_error(error.code, error.read().decode(errors="replace")) from error
    except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
        raise LLMError(f"Could not reach the model: {error}", True) from error


_rate_lock = threading.Lock()


def wait_for_slot(path: Path, per_minute: int, deadline: float, on_step=None) -> None:
    """Keep requests under the free tier's per-minute limit.

    The times of recent requests are kept in a file, so that separate worker
    processes and parallel steps share one limit.
    """
    while True:
        with _rate_lock:
            try:
                recent = json.loads(path.read_text())
            except (OSError, ValueError):
                recent = []
            now = time.time()
            recent = [t for t in recent if now - t < 60]
            if len(recent) < per_minute:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(recent + [now]))
                return
            wait = 60 - (now - min(recent)) + 0.5
        if now + wait >= deadline:
            raise LLMError("Time limit reached while waiting for the per-minute request limit")
        if on_step:
            on_step(f"Waiting {wait:.0f} seconds to stay within {per_minute} requests a minute")
        time.sleep(wait)


class GeminiClient:
    URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

    def __init__(self, settings: Settings):
        self.settings = settings
        self.model = settings.model
        self.key = os.environ.get("GEMINI_API_KEY", "")
        if not self.key:
            raise LLMError("GEMINI_API_KEY is missing. Copy .env.example to .env and add your key.")

    def wait_turn(self, deadline: float, on_step=None) -> None:
        per_minute = int(os.environ.get("LCF_RPM", "14"))
        if per_minute > 0:
            wait_for_slot(PROJECT_ROOT / "results/rate.json", per_minute, deadline, on_step)

    @staticmethod
    def contents(messages: list[dict]) -> list[dict]:
        turns: list[dict] = []
        for message in messages:
            if message["role"] == "assistant":
                # Sent back unchanged: Gemini 3 needs its thought signatures.
                turns.append(message.get("raw") or
                             {"role": "model", "parts": [{"text": message["text"] or " "}]})
                continue
            if message["role"] == "tool":
                response = {"name": message["name"], "response": message["result"]}
                if message.get("id"):
                    response["id"] = message["id"]
                part = {"functionResponse": response}
            else:
                part = {"text": message["text"]}
            if turns and turns[-1]["role"] == "user":
                turns[-1]["parts"].append(part)
            else:
                turns.append({"role": "user", "parts": [part]})
        return turns

    def generate(self, system: str, messages: list[dict], tools: list[dict],
                 force_tool: str | None, timeout: float) -> Reply:
        mode = {"mode": "AUTO"}
        if force_tool:
            mode = {"mode": "ANY", "allowedFunctionNames": [force_tool]}
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": self.contents(messages),
            "tools": [{"functionDeclarations": tools}],
            "toolConfig": {"functionCallingConfig": mode},
        }
        if self.settings.temperature is not None:
            body["generationConfig"] = {"temperature": self.settings.temperature}
        data = post_json(self.URL.format(model=self.model), body,
                         {"x-goog-api-key": self.key}, timeout)
        usage = data.get("usageMetadata", {})
        candidates = data.get("candidates") or []
        content = (candidates[0].get("content") if candidates else None) or {}
        parts = content.get("parts") or []
        calls = [{"id": p["functionCall"].get("id"), "name": p["functionCall"]["name"],
                  "args": p["functionCall"].get("args") or {}}
                 for p in parts if "functionCall" in p]
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        output = usage.get("candidatesTokenCount")
        if output is not None or usage.get("thoughtsTokenCount") is not None:
            output = (output or 0) + (usage.get("thoughtsTokenCount") or 0)
        return Reply(text, calls, {"role": "model", "parts": parts} if parts else None,
                     usage.get("promptTokenCount"), output)


class OllamaClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.model = settings.model

    @staticmethod
    def chat_messages(system: str, messages: list[dict]) -> list[dict]:
        chat = [{"role": "system", "content": system}]
        for message in messages:
            if message["role"] == "tool":
                chat.append({"role": "tool", "tool_name": message["name"],
                             "content": json.dumps(message["result"])})
            elif message["role"] == "assistant":
                item = {"role": "assistant", "content": message["text"] or ""}
                if message["tool_calls"]:
                    item["tool_calls"] = [
                        {"type": "function",
                         "function": {"index": i, "name": c["name"], "arguments": c["args"]}}
                        for i, c in enumerate(message["tool_calls"])]
                chat.append(item)
            else:
                chat.append({"role": "user", "content": message["text"]})
        return chat

    def generate(self, system: str, messages: list[dict], tools: list[dict],
                 force_tool: str | None, timeout: float) -> Reply:
        options: dict = {"num_ctx": self.settings.num_ctx}
        if self.settings.temperature is not None:
            options["temperature"] = self.settings.temperature
        body = {"model": self.model, "stream": False, "think": False, "keep_alive": "30m",
                "options": options}
        wanted = next((t for t in tools if t["name"] == force_tool), None)
        if wanted:
            # Ollama cannot force a tool, but it can hold the answer to the tool's own form.
            system += (f"\n\nAnswer only with JSON for {wanted['name']}: "
                       f"{wanted.get('description', '')}\nIts form: "
                       f"{json.dumps(wanted['parameters'])}")
            body["format"] = wanted["parameters"]
        else:
            body["tools"] = [{"type": "function", "function": t} for t in tools]
        body["messages"] = self.chat_messages(system, messages)
        self.check_size(body)
        data = self.send(body, timeout)
        message = data.get("message", {})
        text = message.get("content") or ""
        calls = [{"id": None, "name": c["function"]["name"],
                  "args": c["function"].get("arguments") or {}}
                 for c in message.get("tool_calls") or []]
        if wanted and not calls:
            try:
                args = json.loads(text[text.index("{"):text.rindex("}") + 1])
            except ValueError as error:
                raise LLMError("The local model's answer was not in the form asked for",
                               True) from error
            calls = [{"id": None, "name": force_tool, "args": args}]
        return Reply(text, calls, None, data.get("prompt_eval_count"), data.get("eval_count"))

    def check_size(self, body: dict) -> None:
        """Ollama silently drops the start of a prompt that is too long. Stop instead."""
        size = len(json.dumps([body["messages"], body.get("tools", [])], ensure_ascii=False))
        needed = int(size / 4) + 1000  # about four characters a token, and room to answer
        if needed > self.settings.num_ctx:
            raise LLMError(f"This step needs about {needed} tokens but the local model is set to "
                           f"{self.settings.num_ctx}. Raise LCF_NUM_CTX in .env.")

    def send(self, body: dict, timeout: float) -> dict:
        try:
            return post_json(f"{self.settings.ollama_url}/api/chat", body, {}, timeout)
        except LLMError as error:
            if str(error).startswith("HTTP 404"):
                raise LLMError(f"Ollama does not have {self.model}. "
                               f"Run: ollama pull {self.model}") from error
            if "does not support thinking" in str(error):  # an older model or Ollama
                return self.send({k: v for k, v in body.items() if k != "think"}, timeout)
            raise


class GroqClient:
    """Groq's OpenAI-style chat API."""
    URL = "https://api.groq.com/openai/v1/chat/completions"
    KEY, RPM, RATE_FILE = "GROQ_API_KEY", ("LCF_GROQ_RPM", "9"), "results/rate_groq.json"
    EXTRA: dict = {}
    PATIENCE = float("inf")  # seconds to wait for one answer, within the run's own limit

    def __init__(self, settings: Settings):
        self.settings = settings
        self.model = settings.model
        self.key = os.environ.get(self.KEY, "")
        if not self.key:
            raise LLMError(f"{self.KEY} is missing. Add it to .env.")

    def wait_turn(self, deadline: float, on_step=None) -> None:
        per_minute = int(os.environ.get(*self.RPM))
        if per_minute > 0:
            wait_for_slot(PROJECT_ROOT / self.RATE_FILE, per_minute, deadline, on_step)

    @staticmethod
    def chat_messages(system: str, messages: list[dict]) -> list[dict]:
        chat = [{"role": "system", "content": system}]
        waiting: list[str] = []  # ids of tool calls still to be answered, in order
        for number, message in enumerate(messages):
            if message["role"] == "tool":
                chat.append({"role": "tool", "tool_call_id": waiting.pop(0),
                             "content": json.dumps(message["result"])})
            elif message["role"] == "assistant":
                item = {"role": "assistant", "content": message["text"] or ""}
                calls = message["tool_calls"]
                if calls:
                    waiting = [c["id"] or f"call_{number}_{i}" for i, c in enumerate(calls)]
                    item["tool_calls"] = [
                        {"id": call_id, "type": "function", "function": {
                            "name": c["name"], "arguments": json.dumps(c["args"])}}
                        for call_id, c in zip(waiting, calls)]
                chat.append(item)
            else:
                chat.append({"role": "user", "content": message["text"]})
        return chat

    def generate(self, system: str, messages: list[dict], tools: list[dict],
                 force_tool: str | None, timeout: float) -> Reply:
        body = {
            **self.EXTRA, "model": self.model,
            "messages": self.chat_messages(system, messages),
            "tools": [{"type": "function", "function": t} for t in tools],
            "tool_choice": {"type": "function", "function": {"name": force_tool}}
            if force_tool else "auto",
        }
        if self.settings.temperature is not None:
            body["temperature"] = self.settings.temperature
        try:
            data = post_json(self.URL, body, {"Authorization": f"Bearer {self.key}",
                                              "User-Agent": "living-case-file/1.0"},
                             min(timeout, self.PATIENCE))
        except LLMError as error:
            # A badly formed call. Asking again often works.
            if any(code in str(error) for code in ("tool_use_failed", "output_parse_failed")):
                error.retry = True
            raise
        choice = (data.get("choices") or [{}])[0]
        if choice.get("finish_reason") == "length":  # half an answer must not pass for an empty one
            raise LLMError("The model's answer was cut off at its length limit", True)
        message = choice.get("message", {})
        calls = []
        for call in message.get("tool_calls") or []:
            try:
                args = json.loads(call["function"].get("arguments") or "{}")
            except ValueError:
                args = {}
            calls.append({"id": call.get("id"), "name": call["function"]["name"],
                          "args": args if isinstance(args, dict) else {}})
        usage = data.get("usage", {})
        return Reply(message.get("content") or "", calls, None,
                     usage.get("prompt_tokens"), usage.get("completion_tokens"))


class NvidiaClient(GroqClient):
    """build.nvidia.com serves the same style of chat API."""
    URL = "https://integrate.api.nvidia.com/v1/chat/completions"
    KEY, RPM, RATE_FILE = "NVIDIA_API_KEY", ("LCF_NVIDIA_RPM", "9"), "results/rate_nvidia.json"
    # A rare request hangs; nearly all answer within 81 seconds. Long research answers need more.
    PATIENCE = float(os.environ.get("LCF_NVIDIA_PATIENCE") or 120)
    EXTRA = {"max_tokens": 16384}  # room to reason and still finish the call


def make_client(settings: Settings):
    if settings.provider == "nvidia":
        return NvidiaClient(settings)
    if settings.provider == "groq":
        return GroqClient(settings)
    if settings.provider == "gemini":
        return GeminiClient(settings)
    if settings.provider == "ollama":
        return OllamaClient(settings)
    raise LLMError(f"Unknown LCF_PROVIDER: {settings.provider}")


JUDGE_MODEL = "gemini-3.1-flash-lite"


def judge_client(client):
    """The model that marks a run, which should not be the model that did it.

    LCF_JUDGE_MODEL names it. A client with no settings, such as a test double, marks itself.
    """
    name = os.environ.get("LCF_JUDGE_MODEL") or (
        JUDGE_MODEL if isinstance(client, GeminiClient) else "")
    settings = getattr(client, "settings", None)
    return make_client(replace(settings, model=name)) if settings and name else client


def make_quick_client(settings: Settings):
    """A second, lighter model for quick steps, if LCF_QUICK_MODEL names one."""
    name = os.environ.get("LCF_QUICK_MODEL")
    return make_client(replace(settings, model=name)) if name else None


def generate_with_retry(client, store, *, max_calls: int, deadline: float, on_step=None,
                        count_failed: bool = True, **request) -> Reply:
    """Call the model. Every attempt, including a failed one, uses up the budget.

    With count_failed=False only answered requests do, so that a busy service does not
    shorten one run and not another. The deadline then limits the attempts.
    """
    delay = 4.0
    while True:
        used = store.usage()
        if used["model_calls"] - (0 if count_failed else used["failed_model_calls"]) >= max_calls:
            raise LLMError("Model call limit reached")
        if wait_turn := getattr(client, "wait_turn", None):
            wait_turn(deadline, on_step)  # waiting is not a model call
        remaining = deadline - time.time()
        if remaining <= 1:
            raise LLMError("Time limit reached")
        started = time.time()
        try:
            reply = client.generate(timeout=remaining, **request)
        except LLMError as error:
            store.count_model_call(client.model, "error", None, None, time.time() - started)
            store.log("model_error", error=str(error))
            daily = "per day" in str(error)  # it will not clear while we wait
            if not error.retry or daily or time.time() + delay >= deadline:
                raise
            if on_step:
                on_step(f"The model is busy. Trying again in {delay:.0f} seconds")
            if str(error).startswith("HTTP 429"):
                delay = max(delay, 20.0)
            time.sleep(delay)
            delay *= 2
            continue
        store.count_model_call(client.model, "ok", reply.input_tokens, reply.output_tokens,
                               time.time() - started)
        return reply
