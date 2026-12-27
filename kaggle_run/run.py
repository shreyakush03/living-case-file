"""Runs Tasks 3 and 4, or Task 5, on an open model inside a Kaggle notebook.

notebook.ipynb starts Tasks 3 and 4. notebook_task5.ipynb sets LCF_KAGGLE_TASK=5.

1. prepare   copy the project to fast storage, install packages, start Ollama
2. check     scripted tests, then real tool calls, so a bad setup stops before using GPU hours
3. run       Task 3 (16 runs) and Task 4 (6 runs) at the same time, one graphics card each;
             or all of Task 5: prompts first, then the other steps on both cards
4. save      lcf_results.zip in the notebook's output, whatever happened

To carry on after a cut-off, add the earlier notebook's output as an input and run again.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

MODEL = os.environ.get("LCF_OPEN_MODEL", "qwen3.5:9b")
JUDGE = os.environ.get("LCF_OPEN_JUDGE", "gemma4:latest")  # not the model that did the work
TASK = os.environ.get("LCF_KAGGLE_TASK", "3 and 4")
HOURS = 10.5                                               # Kaggle ends a session at 12
SOURCE = Path(__file__).resolve().parents[1]               # read-only, under /kaggle/input
WORK = Path("/tmp/living-case-file")
OUT = Path("/kaggle/working/lcf_results.zip")
STARTED = time.time()
PORTS = (11434, 11435)  # one Ollama for each graphics card

CHECK = """
import sys
from lcf.config import Settings
from lcf.llm import make_client, judge_client
from lcf.tools import CATALOGUE
client = make_client(Settings.from_env()); judge = judge_client(client)
assert judge.model != client.model, "the judge must be a different model"
form = {"name": "finding", "description": "Say when the invoice was paid.",
        "parameters": {"type": "object", "required": ["date", "quote"], "properties": {
            "date": {"type": "string"}, "quote": {"type": "string"}}}}
bad = 0
for who in (client, judge):
    for _ in range(3):
        reply = who.generate(system="Answer only from the document.", tools=[form],
                             force_tool="finding", timeout=600, messages=[{"role": "user",
                             "text": "The buyer paid the invoice on 4 May."}])
        good = "4 May" in str(reply.tool_calls[0]["args"].get("quote", ""))
        print(who.model, "filled in the form" if good else "did NOT fill in the form", flush=True)
        bad += not good
for _ in range(3):
    reply = client.generate(system="Use the tools to answer.", force_tool=None, timeout=600,
                            tools=[CATALOGUE["list_documents"], CATALOGUE["read_document"]],
                            messages=[{"role": "user", "text": "Which documents are in this matter?"}])
    good = any(c["name"] == "list_documents" for c in reply.tool_calls)
    print(client.model, "chose the right tool" if good else "did NOT choose the tool", flush=True)
    bad += not good
sys.exit("The models are not reliable enough to start." if bad > 2 else 0)
"""


def say(text: str) -> None:
    print(f"[{(time.time() - STARTED) / 60:6.1f} min] {text}", flush=True)


def left() -> float:
    return HOURS * 3600 - (time.time() - STARTED)


def run(name: str, command: list, env: dict | None = None, must: bool = True) -> int:
    """Run one step, showing its output as it comes. It is stopped when the time is up."""
    say(f"START {name}")
    try:
        code = subprocess.run([str(c) for c in command], cwd=WORK, env=env,
                              timeout=max(1, left())).returncode
    except subprocess.TimeoutExpired:
        code = -1
        say("Time is up. Finished runs are kept.")
    say(f"END {name}, exit {code}")
    if code and must:
        raise SystemExit(f"{name} failed, so nothing after it was run.")
    return code


def side_by_side(jobs: list[tuple]) -> None:
    """Run (name, command, env) jobs together. Each line shows which job wrote it."""
    def work(name: str, command: list, env: dict) -> None:
        say(f"START {name}")
        process = subprocess.Popen(command, cwd=WORK, env=env, text=True, encoding="utf-8",
                                   errors="replace", stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT)
        timer = threading.Timer(max(1, left()), process.kill)
        timer.start()
        for line in process.stdout:
            print(f"{name} | {line}", end="", flush=True)
        code = process.wait()
        timer.cancel()
        say(f"END {name}, exit {code}")

    threads = [threading.Thread(target=work, args=job) for job in jobs]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()


def start_ollama(card: int, port: int) -> None:
    log = open(f"/tmp/ollama{card}.log", "w")
    subprocess.Popen(["ollama", "serve"], stdout=log, stderr=log, env={
        **os.environ, "CUDA_VISIBLE_DEVICES": str(card), "OLLAMA_HOST": f"127.0.0.1:{port}",
        "OLLAMA_NUM_PARALLEL": "1"})
    for _ in range(60):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/version", timeout=2)
            return
        except OSError:
            time.sleep(1)
    raise SystemExit(f"Ollama did not start. See /tmp/ollama{card}.log")


def warm_up(model: str, port: int, size: str) -> None:
    """Load a model before timed cases, so that loading does not use up a case's 180 seconds."""
    body = {"model": model, "keep_alive": "2h", "options": {"num_ctx": int(size)}}
    request = urllib.request.Request(f"http://127.0.0.1:{port}/api/generate",
                                     json.dumps(body).encode(), {"Content-Type": "application/json"})
    urllib.request.urlopen(request, timeout=600).read()
    say(f"Loaded {model} on port {port}")


def tasks_3_and_4(python: str, urls: list[dict]) -> None:
    side_by_side([("Task 3", [python, "-m", "evals.research_benchmark"], urls[0]),
                  ("Task 4", [python, "-m", "evals.story_eval"], urls[1])])


def task_5(python: str, urls: list[dict]) -> None:
    """Prompts come first because the proposed system uses the one that is kept."""
    step = lambda name: [python, "-m", "evals.experiments", name]
    size = urls[0]["LCF_NUM_CTX"]
    warm_up(MODEL, PORTS[0], size)
    run("prompts", step("prompts"), urls[0])
    for port in PORTS:
        warm_up(MODEL, port, size)
    side_by_side([("benchmark", step("benchmark"), urls[0]),
                  ("ablation and budget", ["bash", "-c", f"{python} -m evals.experiments ablation "
                                           f"&& {python} -m evals.experiments budget"], urls[1])])
    warm_up(JUDGE, PORTS[0], size)
    run("evaluators", step("evaluators"), urls[0])


def prepare() -> dict:
    data = next(SOURCE.parent.rglob("story/characters.json")).parents[1]
    shutil.copytree(SOURCE, WORK, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("VAIDH_Agentic_AI_Data_230"))
    for earlier in Path("/kaggle/input").rglob("lcf_results.zip"):
        with zipfile.ZipFile(earlier) as archive:
            archive.extractall(WORK)
        say(f"Carrying on from {earlier}")
    run("graphics cards", ["nvidia-smi", "-L"])
    run("install Ollama", ["bash", "-c", "(apt-get update -qq && apt-get install -y -qq zstd) "
                           ">/dev/null 2>&1; curl -fsSL https://ollama.com/install.sh | sh"])
    cards = subprocess.run(["nvidia-smi", "-L"], capture_output=True, text=True).stdout.count("GPU ")
    if cards < 2:
        raise SystemExit("Set the Accelerator to GPU T4 x2: this needs two graphics cards.")
    for card, port in enumerate(PORTS):
        start_ollama(card, port)
    for model in (MODEL, JUDGE):
        run(f"download {model}", ["bash", "-c", f"ollama pull {model} >/tmp/pull.log 2>&1 "
                                  "|| (tail -5 /tmp/pull.log; exit 1)"])
    run("package installer", [sys.executable, "-m", "pip", "install", "-q", "uv"])
    run("new environment", [sys.executable, "-m", "uv", "venv", "-q", "--python", "3.13", "/tmp/venv"])
    run("packages", [sys.executable, "-m", "uv", "pip", "install", "-q", "--python",
                     "/tmp/venv/bin/python", "-r", WORK / "kaggle_run/requirements.txt"])
    # The notebook has settings of its own, which must not reach the experiments.
    kept = {k: v for k, v in os.environ.items() if not k.startswith(("LCF_", "PYTHON", "MPL"))}
    return {**kept, "LCF_DATA": str(data), "LCF_PROVIDER": "ollama", "LCF_MODEL": MODEL,
            "LCF_JUDGE_MODEL": JUDGE, "LCF_NUM_CTX": "32768", "LCF_TIME_SCALE": "3",
            "PYTHONUNBUFFERED": "1"}


def save() -> None:
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted((WORK / "results").rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(WORK))
    say(f"Saved {OUT}")


def main() -> None:
    python = "/tmp/venv/bin/python"
    try:
        env = prepare()
        urls = [{**env, "OLLAMA_URL": f"http://127.0.0.1:{port}"} for port in PORTS]
        for name in ("test_investigation.py", "test_evaluator.py", "test_workflow.py"):
            run(name, [python, "-m", "unittest", "discover", "tests", "-p", name], env)
        run("model check", [python, "-c", CHECK], urls[0])
        (task_5 if TASK == "5" else tasks_3_and_4)(python, urls)
        for port in PORTS:
            run("where the models are loaded", ["ollama", "ps"],
                {**os.environ, "OLLAMA_HOST": f"127.0.0.1:{port}"}, must=False)
    finally:
        if (WORK / "results").exists():
            save()


if __name__ == "__main__":
    main()
