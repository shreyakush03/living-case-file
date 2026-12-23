"""The door between n8n or the app and the investigation engine.

Start it on this computer only:
    python -m uvicorn api.main:app --host 127.0.0.1 --port 8000

Every request except /health needs the X-API-Token header, set by LCF_API_TOKEN.
The token proves which program is calling, not which lawyer: the app has no login
yet, so actor_id is taken from the caller. Permissions still apply to that person.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import queue
import threading
import urllib.request
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, Header, HTTPException, Request

from evals import research_benchmark as benchmark

from lcf.config import DATA_ROOT, PROJECT_ROOT, Settings, load_env
from lcf.investigation.runner import run_one
from lcf.library import Library, read_jsonl
from lcf.llm import make_client
from lcf.story import load_actors

from .jobs import Jobs
from .schemas import BenchmarkRun, Resume, Start, WorkflowTime

MAX_RESUMES = 5


def reason_for(error: str) -> str:
    """A code the workflow can act on. The message itself stays here."""
    if "restarted" in error:
        return "restart"
    if any(mark in error for mark in ("HTTP 429", "HTTP 500", "HTTP 503", "Could not reach",
                                      "Time limit")):
        return "temporary"
    return "other"


LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1", "host.docker.internal")


def post_event(event: dict) -> bool:
    """Tell n8n. Only an address on this computer is ever used."""
    url = os.environ.get("LCF_N8N_WEBHOOK", "")
    if not url or urlparse(url).hostname not in LOCAL_HOSTS:
        return False
    request = urllib.request.Request(
        url, data=json.dumps(event).encode(), method="POST",
        headers={"Content-Type": "application/json",
                 "X-API-Token": os.environ.get("LCF_API_TOKEN", "")})
    try:
        with urllib.request.urlopen(request, timeout=3):
            return True
    except (OSError, ValueError):
        return False  # it stays in the outbox for n8n to collect


class Engine:
    """Runs investigations one at a time, which also keeps the model's rate limit."""

    def __init__(self, folder: Path, client_factory, notify, benchmark_root: Path):
        self.folder, self.client_factory, self.notify = folder, client_factory, notify
        self.benchmark_root = benchmark_root
        self.benchmarks: dict[str, dict] = {}  # this process only; scores are on disk
        self.jobs = Jobs(folder / "jobs.db")
        self.queue: queue.Queue = queue.Queue()
        self.library = None
        for job in self.jobs.stopped_by_restart():
            self._event("investigation.paused", job, "paused", "restart")
        self.thread = threading.Thread(target=self._work, daemon=True)
        self.thread.start()

    def _event(self, kind: str, job: dict, status: str, reason: str = "") -> None:
        event = self.jobs.emit(kind, job, status, reason)
        if self.notify(event):
            self.jobs.delivered(event["event_id"])

    def _work(self) -> None:
        while (item := self.queue.get()) is not None:
            if item[0] == "benchmark":
                self._benchmark(*item[1:])
                continue
            investigation_id, resume, answer = item
            job = self.jobs.get(investigation_id)
            if not self.jobs.claim(investigation_id, ("queued",), "running"):
                continue
            try:
                self._run(job, resume, answer)
            except Exception as error:  # the worker must survive any one run
                self.jobs.set(investigation_id, "failed", f"{type(error).__name__}: {error}")
                self._event("investigation.failed", job, "failed")

    def _run(self, job: dict, resume: bool, answer: str | None) -> None:
        params = json.loads(job["params"])
        self.library = self.library or Library(DATA_ROOT)
        folder = self.folder / job["id"]
        result = run_one(
            params["strategy"], params["item"], params["profile"], self.library,
            self.client_factory(), folder=folder, budget=params["budget"],
            resume=resume and (folder / "state.db").exists(), answer=answer,
            human_review=params["human_review"],
            on_step=lambda text: self.jobs.progress(job["id"], text))
        status = result["status"]
        self.jobs.set(job["id"], status, result.get("error", ""))
        self._event(f"investigation.{status}", job, status,
                    reason_for(result.get("error", "")) if status == "paused" else "")
        if status == "finished" and any(c["status"] == "contradicted"
                                        for c in result["state"].get("claims", [])):
            self._event("investigation.contradiction", job, status)

    def _benchmark(self, key: str, body: dict) -> None:
        self.benchmarks[key] = {"status": "running"}
        try:
            self.library = self.library or Library(DATA_ROOT)
            client = self.client_factory()
            row = benchmark.run_config(
                body["strategy"], body["question_id"], body["profile"], self.library, client,
                root=self.benchmark_root, again=body["again"])
            if row["status"] == "finished":
                benchmark.verifier_test(client.model, body["question_id"], body["profile"],
                                        self.library, client, self.benchmark_root)
            status = row["status"] if row["status"] in ("finished", "failed") else "paused"
            self.benchmarks[key] = {
                "status": status, "model": client.model, "metrics": row,
                "reason": reason_for(row.get("error", "")) if status == "paused" else ""}
        except Exception as error:  # the worker must survive any one run
            self.benchmarks[key] = {"status": "failed", "error": f"{type(error).__name__}: {error}"}

    def stop(self) -> None:
        self.queue.put(None)
        self.thread.join(timeout=10)
        self.jobs.close()


def create_app(folder: Path | None = None, client_factory=None, notify=post_event,
               benchmark_root: Path | None = None) -> FastAPI:
    load_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if len(os.environ.get("LCF_API_TOKEN", "")) < 16:
            raise RuntimeError("Set LCF_API_TOKEN to at least 16 characters in .env")
        app.state.engine = Engine(
            folder or PROJECT_ROOT / "results/api",
            client_factory or (lambda: make_client(Settings.from_env())), notify,
            benchmark_root or (folder / "benchmark" if folder else benchmark.OUT))
        yield
        app.state.engine.stop()

    app = FastAPI(title="Living Case File: investigations", lifespan=lifespan)

    def authorised(x_api_token: str = Header("")) -> None:
        if not hmac.compare_digest(x_api_token.encode(),
                                   os.environ.get("LCF_API_TOKEN", "").encode()):
            raise HTTPException(401, "Missing or wrong X-API-Token")

    def engine(request: Request) -> Engine:
        return request.app.state.engine

    def person(actor_id: str) -> dict:
        found = load_actors(DATA_ROOT).get(actor_id)
        if not found:
            raise HTTPException(403, "Unknown person")
        return found

    def readable(investigation_id: str, actor_id: str, running: Engine) -> dict:
        """Same answer for missing and forbidden, so a refusal reveals nothing."""
        reader, job = person(actor_id), running.jobs.get(investigation_id)
        if (not job or job["matter"] not in reader["allowed_matters"]
                or not set(json.loads(job["visibility"])) <= set(reader["allowed_visibility"])):
            raise HTTPException(404, "No such investigation is available to you")
        return job

    def summary(job: dict) -> dict:
        return {"investigation_id": job["id"], "status": job["status"], "error": job["error"],
                "created": job["created"], "updated": job["updated"]}

    def saved(running: Engine, job: dict) -> dict:
        path = running.folder / job["id"] / "result.json"
        if not path.exists():
            raise HTTPException(409, f"There is no result yet. Status: {job['status']}")
        return json.loads(path.read_text(encoding="utf-8"))

    @app.get("/health")
    def health() -> dict:
        return {"ok": True}

    guard = [Depends(authorised)]

    @app.post("/investigations", status_code=202, dependencies=guard)
    def start(body: Start, running: Engine = Depends(engine)) -> dict:
        who = person(body.actor_id)
        if body.question_id:
            questions = {q["question_id"]: q
                         for q in read_jsonl(DATA_ROOT / "research/questions.jsonl")}
            if body.question_id not in questions:
                raise HTTPException(404, "Unknown question_id")
            item = {**questions[body.question_id], "actor_id": body.actor_id}
            matter = item["matter"]
        else:
            item = {"question": body.question, "actor_id": body.actor_id}
            matter = who["allowed_matters"][0]
        if matter not in who["allowed_matters"]:
            raise HTTPException(403, "This person may not work on that matter")
        item["matter_id"] = matter
        params = {"item": item, "strategy": body.strategy, "profile": body.profile,
                  "budget": body.budget.model_dump(), "human_review": body.human_review}
        fingerprint = hashlib.sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()
        try:
            job, new = running.jobs.create(
                actor_id=body.actor_id, matter=matter,
                visibility=sorted(who["allowed_visibility"]), request_key=body.request_key,
                fingerprint=fingerprint, params=params)
        except ValueError as error:
            raise HTTPException(409, str(error)) from error
        if new:
            running.queue.put((job["id"], False, None))
        return {**summary(job), "duplicate": not new}

    @app.get("/investigations/{investigation_id}", dependencies=guard)
    def status(investigation_id: str, actor_id: str, running: Engine = Depends(engine)) -> dict:
        job = readable(investigation_id, actor_id, running)
        return {**summary(job), "progress": json.loads(job["progress"])}

    @app.get("/investigations/{investigation_id}/result", dependencies=guard)
    def result(investigation_id: str, actor_id: str, running: Engine = Depends(engine)) -> dict:
        job = readable(investigation_id, actor_id, running)
        data = saved(running, job)
        return {**summary(job), "report": data["state"].get("report", {}),
                "claims": data["state"].get("claims", []), "review": data.get("review"),
                "usage": data["usage"]}

    @app.get("/investigations/{investigation_id}/trace", dependencies=guard)
    def trace(investigation_id: str, actor_id: str, running: Engine = Depends(engine)) -> dict:
        job = readable(investigation_id, actor_id, running)
        return {**summary(job), "trace": saved(running, job)["state"].get("history", [])}

    @app.post("/investigations/{investigation_id}/resume", status_code=202, dependencies=guard)
    def resume(investigation_id: str, body: Resume, running: Engine = Depends(engine)) -> dict:
        job = readable(investigation_id, body.actor_id, running)
        if "team_internal" not in person(body.actor_id)["allowed_visibility"]:
            raise HTTPException(403, "Only the firm's team may resume an investigation")
        if job["status"] == "needs_review" and not body.answer:
            raise HTTPException(422, "This investigation is waiting for an answer")
        if job["status"] == "paused" and body.answer:
            raise HTTPException(422, "No question is waiting. Resume without an answer")
        answer = body.answer if job["status"] == "needs_review" else None
        if job["resumes"] >= MAX_RESUMES:
            raise HTTPException(409, "This investigation was resumed too many times")
        if not running.jobs.claim(investigation_id, ("paused", "needs_review"), "queued"):
            raise HTTPException(409, f"Nothing to resume. Status: {job['status']}")
        running.jobs.resumed(investigation_id)
        running.queue.put((investigation_id, True, answer))
        return {"investigation_id": investigation_id, "status": "queued"}

    # --- the comparison: numbers only, never the reference wording ------------
    @app.post("/benchmarks/runs", status_code=202, dependencies=guard)
    def benchmark_start(body: BenchmarkRun, running: Engine = Depends(engine)) -> dict:
        key = f"{body.question_id}-{body.strategy}-{body.profile}"
        if running.benchmarks.get(key, {}).get("status") not in ("queued", "running"):
            running.benchmarks[key] = {"status": "queued"}
            running.queue.put(("benchmark", key, body.model_dump()))
        return {"key": key, "status": running.benchmarks[key]["status"]}

    @app.get("/benchmarks/runs/{key}", dependencies=guard)
    def benchmark_status(key: str, running: Engine = Depends(engine)) -> dict:
        if key not in running.benchmarks:
            raise HTTPException(404, "That run was not started since the API last restarted")
        return {"key": key, **running.benchmarks[key]}

    @app.post("/benchmarks/runs/{key}/time", dependencies=guard)
    def benchmark_time(key: str, body: WorkflowTime, running: Engine = Depends(engine)) -> dict:
        """What the workflow added on top of the engine's own time."""
        run = running.benchmarks.get(key, {})
        if run.get("status") != "finished":
            raise HTTPException(409, "Only a finished run can be timed")
        path = benchmark.folder_for(run["model"], run["metrics"]["strategy"],
                                    run["metrics"]["question_id"], run["metrics"]["profile"],
                                    running.benchmark_root) / "score.json"
        row = benchmark.read(path)
        if "orchestration_seconds" not in row and body.seconds >= row["seconds"]:
            row["orchestration_seconds"] = round(body.seconds - row["seconds"], 1)
            benchmark.write(path, row)
        return {"orchestration_seconds": row.get("orchestration_seconds")}

    @app.get("/benchmarks/summary", dependencies=guard)
    def benchmark_summary(running: Engine = Depends(engine)) -> dict:
        return benchmark.summarise(running.client_factory().model, running.benchmark_root)

    @app.get("/events", dependencies=guard)
    def events(running: Engine = Depends(engine)) -> dict:
        return {"events": running.jobs.undelivered()}

    @app.post("/events/{event_id}/ack", dependencies=guard)
    def acknowledge(event_id: int, running: Engine = Depends(engine)) -> dict:
        if not running.jobs.delivered(event_id):
            raise HTTPException(404, "No such event")
        return {"ok": True}

    return app


app = create_app()
