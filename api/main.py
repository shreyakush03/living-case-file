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
from lcf.investigation import living
from lcf.investigation.checkpoints import saved_state
from lcf.investigation.graphs import STRATEGIES
from lcf.investigation.runner import check_one, run_one
from lcf.library import PROFILES, Library, read_jsonl
from lcf.llm import make_client
from lcf.story import load_actors, make_actor

from .jobs import Jobs
from .schemas import BenchmarkRun, Citation, Evidence, Resume, ReviewLink, Start, Stop, WorkflowTime

MAX_RESUMES = 5
WORKINGS = ("issues", "plan", "claims", "findings", "objections", "previous_findings",
            "contradictions", "missing_facts", "unavailable", "route", "rounds", "budget",
            "history", "stop_reason")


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


class Stopped(Exception):
    """Someone asked for this run to stop."""


class Engine:
    """Runs investigations one at a time, which also keeps the model's rate limit."""

    def __init__(self, folder: Path, client_factory, notify, benchmark_root: Path,
                 matter_root: Path):
        self.folder, self.client_factory, self.notify = folder, client_factory, notify
        self.benchmark_root, self.matter_root = benchmark_root, matter_root
        self.benchmarks: dict[str, dict] = {}  # this process only; scores are on disk
        self.jobs = Jobs(folder / "jobs.db")
        self.queue: queue.Queue = queue.Queue()
        self.library, self.stopping = None, False
        for job in self.jobs.stopped_by_restart():
            self._event("investigation.paused", job, "paused", "restart")
        self.thread = threading.Thread(target=self._work, daemon=True)
        self.thread.start()

    def _event(self, kind: str, job: dict, status: str, reason: str = "") -> None:
        self.tell(self.jobs.emit(kind, job, status, reason))

    def tell(self, event: dict) -> None:
        if self.notify(event):
            self.jobs.delivered(event["event_id"])

    def _work(self) -> None:
        while (item := self.queue.get()) is not None:
            if item[0] == "benchmark":
                self._benchmark(*item[1:])
                continue
            if item[0] == "all benchmarks":
                self._all_benchmarks()
                continue
            investigation_id, resume, answer = item
            job = self.jobs.get(investigation_id)
            if not self.jobs.claim(investigation_id, ("queued",), "running"):
                continue
            try:
                self._run(job, resume, answer)
            except Stopped:
                pass
            except Exception as error:  # the worker must survive any one run
                self.jobs.set(investigation_id, "failed", f"{type(error).__name__}: {error}")
                self._event("investigation.failed", job, "failed")

    def _step(self, investigation_id: str, text: str) -> None:
        if self.jobs.get(investigation_id)["status"] == "stopped":
            raise Stopped
        self.jobs.progress(investigation_id, text)

    def _run(self, job: dict, resume: bool, answer: str | None) -> None:
        params = json.loads(job["params"])
        self.library = self.library or Library(DATA_ROOT)
        folder = self.folder / job["id"]
        follow_up = params.get("kind") == "follow_up"
        shared = {"folder": folder, "answer": answer, "human_review": params["human_review"],
                  "resume": resume and (folder / "state.db").exists(),
                  "on_step": lambda text: self._step(job["id"], text)}
        if params.get("kind") == "citation":
            living.open_matter(self.matter_root).close()
            result = check_one(params["citation"], job["actor_id"], self.library,
                               self.client_factory(), folder=folder, on_step=shared["on_step"],
                               matter_file=self.matter_root / "state.db")
        elif follow_up:
            result = living.follow_up(
                params["documents"], matter=job["matter"], asked=params["asked"],
                matter_folder=self.matter_root, library=self.library,
                client=self.client_factory(), **shared)
        else:
            if params.get("remember"):
                living.open_matter(self.matter_root).close()
                shared["matter_file"] = self.matter_root / "state.db"
            result = run_one(params["strategy"], params["item"], params["profile"], self.library,
                             self.client_factory(), budget=params["budget"],
                             records_file=self.matter_root / "state.db", **shared)
            if (params.get("remember") and result["status"] == "finished"
                    and self.jobs.get(job["id"])["status"] != "stopped"):
                self._remember(job, params, result)
        status = result["status"]
        if self.jobs.get(job["id"])["status"] == "stopped":
            return
        self.jobs.set(job["id"], status, result.get("error", ""))
        self._event(f"investigation.{status}", job, status,
                    reason_for(result.get("error", "")) if status == "paused" else "")
        # A follow-up never raises another one, so evidence cannot start an endless chain.
        if status == "finished" and not params.get("kind") and any(
                c["status"] == "contradicted" for c in result["state"].get("claims", [])):
            self._event("investigation.contradiction", job, status)

    def _remember(self, job: dict, params: dict, result: dict) -> None:
        store = living.open_matter(self.matter_root)
        try:
            actor = make_actor(load_actors(DATA_ROOT)[job["actor_id"]])
            living.save_findings(store, actor, job["matter"], params["item"]["question"],
                                 result["state"])
        finally:
            store.close()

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

    def _all_benchmarks(self) -> None:
        """The runs still missing, one after another. A quota stop ends it; ask again later."""
        self.benchmarks["all"] = {"status": "running"}
        for question_id in benchmark.QUESTIONS:
            for profile in PROFILES:
                for strategy in STRATEGIES:
                    key = f"{question_id}-{strategy}-{profile}"
                    self.benchmarks["all"]["now"] = key
                    self._benchmark(key, {"strategy": strategy, "question_id": question_id,
                                          "profile": profile, "again": False})
                    if self.benchmarks[key]["status"] == "paused" or self.stopping:
                        self.benchmarks["all"] = {"status": "paused", "now": key}
                        return
        self.benchmarks["all"] = {"status": "finished"}

    def stop(self) -> None:
        self.stopping = True
        self.queue.put(None)
        self.thread.join(timeout=10)
        self.jobs.close()


def create_app(folder: Path | None = None, client_factory=None, notify=post_event,
               benchmark_root: Path | None = None,
               matter_root: Path | None = None) -> FastAPI:
    load_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if len(os.environ.get("LCF_API_TOKEN", "")) < 16:
            raise RuntimeError("Set LCF_API_TOKEN to at least 16 characters in .env")
        app.state.engine = Engine(
            folder or PROJECT_ROOT / "results/api",
            client_factory or (lambda: make_client(Settings.from_env())), notify,
            benchmark_root or (folder / "benchmark" if folder else benchmark.OUT),
            matter_root or (folder / "matter" if folder else PROJECT_ROOT / "results/matter"))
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
        return {"ok": True, "model": Settings.from_env().model}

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
        if body.remember:
            item.pop("context_versions", None)  # use what the matter file holds today
        params = {"item": item, "strategy": body.strategy, "profile": body.profile,
                  "budget": body.budget.model_dump(), "human_review": body.human_review,
                  "remember": body.remember}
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

    @app.get("/investigations", dependencies=guard)
    def recent(actor_id: str, running: Engine = Depends(engine)) -> dict:
        """The latest work this person may see, newest first."""
        listed = []
        for job in running.jobs.recent():
            try:
                readable(job["id"], actor_id, running)
            except HTTPException:
                continue
            params = json.loads(job["params"])
            listed.append({**summary(job), "request_key": job["request_key"],
                           "kind": params.get("kind", "investigation"),
                           "strategy": params.get("strategy", "challenger"),
                           "profile": params.get("profile", "plain"),
                           "question": (params.get("item") or params.get("citation") or {}).get(
                               "question") or params.get("asked")
                           or (params.get("citation") or {}).get("claim") or "New evidence"})
        return {"investigations": listed}

    @app.get("/investigations/{investigation_id}/workings", dependencies=guard)
    def workings(investigation_id: str, actor_id: str,
                 running: Engine = Depends(engine)) -> dict:
        """What the run has found so far, read from its last checkpoint."""
        job = readable(investigation_id, actor_id, running)
        state = saved_state(running.folder / job["id"], job["id"])
        return {**summary(job), **{name: state.get(name) for name in WORKINGS},
                "evidence": list((state.get("evidence") or {}).values())}

    @app.post("/citations", status_code=202, dependencies=guard)
    def citation(body: Citation, running: Engine = Depends(engine)) -> dict:
        """Check one citation. Read the verdict from the investigation routes."""
        who = person(body.actor_id)
        asked = body.model_dump(exclude={"actor_id", "request_key"}, exclude_none=True)
        params = {"kind": "citation", "citation": asked, "human_review": False}
        fingerprint = hashlib.sha256(json.dumps([body.actor_id, params], sort_keys=True)
                                     .encode()).hexdigest()
        try:
            job, new = running.jobs.create(
                actor_id=body.actor_id, matter=who["allowed_matters"][0],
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
                "usage": data["usage"], "changes": data.get("changes")}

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

    @app.post("/investigations/{investigation_id}/stop", dependencies=guard)
    def stop(investigation_id: str, body: Stop, running: Engine = Depends(engine)) -> dict:
        """End a run for good. One already asking the model ends after that request."""
        job = readable(investigation_id, body.actor_id, running)
        if "team_internal" not in person(body.actor_id)["allowed_visibility"]:
            raise HTTPException(403, "Only the firm's team may stop an investigation")
        if not running.jobs.claim(investigation_id,
                                  ("queued", "running", "paused", "needs_review"), "stopped"):
            raise HTTPException(409, f"Nothing to stop. Status: {job['status']}")
        return {"investigation_id": investigation_id, "status": "stopped"}

    # --- the lasting matter file ----------------------------------------------
    def member(actor_id: str, matter: str):
        who = person(actor_id)
        if matter not in who["allowed_matters"]:
            raise HTTPException(403, "This person may not work on that matter")
        return make_actor(who)

    @app.post("/matters/{matter}/evidence", status_code=201, dependencies=guard)
    def evidence(matter: str, body: Evidence, running: Engine = Depends(engine)) -> dict:
        actor = member(body.actor_id, matter)
        asked = None
        if body.question_id:
            asked = next((q["question"] for q in read_jsonl(DATA_ROOT / "research/questions.jsonl")
                          if q["question_id"] == body.question_id and q["matter"] == matter), None)
            if not asked:
                raise HTTPException(404, "Unknown question_id")
        store = living.open_matter(running.matter_root)
        try:
            documents = [living.from_story(name) for name in body.story_documents]
            documents += [d.model_dump(exclude_none=True) for d in body.documents]
            taken = living.take_in(store, actor, matter, documents)
            if not taken["stored"]:
                return {**taken, "intake_id": None}
            intake_id = living.new_intake(store, {
                "matter": matter, "documents": taken["stored"], "asked": asked,
                "human_review": body.human_review})
        except living.Refused as error:
            raise HTTPException(422, str(error)) from error
        finally:
            store.close()
        running.tell(running.jobs.emit_evidence(intake_id, matter, body.actor_id))
        return {**taken, "intake_id": intake_id}

    @app.post("/evidence/{intake_id}/review", status_code=202, dependencies=guard)
    def review_evidence(intake_id: str, running: Engine = Depends(engine)) -> dict:
        """Recheck the findings this evidence bears on. Asking twice starts one run."""
        store = living.open_matter(running.matter_root)
        try:
            intake = store.get_value(f"intake:{intake_id}")
            if not intake:
                raise HTTPException(404, "No such evidence")
            owner = store.get_value(f"last_researcher:{intake['matter']}")
        finally:
            store.close()
        if not owner:
            return {"status": "nothing_to_review", "investigation_id": None}
        params = {"kind": "follow_up", "documents": intake["documents"], "asked": intake["asked"],
                  "human_review": intake["human_review"]}
        job, new = running.jobs.create(
            actor_id=owner, matter=intake["matter"],
            visibility=sorted(person(owner)["allowed_visibility"]),
            request_key=f"evidence-{intake_id}",
            fingerprint=hashlib.sha256(json.dumps(params, sort_keys=True).encode()).hexdigest(),
            params=params)
        if new:
            running.queue.put((job["id"], False, None))
        return {**summary(job), "actor_id": owner, "duplicate": not new}

    @app.get("/matters/{matter}/findings", dependencies=guard)
    def saved_findings(matter: str, actor_id: str, running: Engine = Depends(engine)) -> dict:
        actor = member(actor_id, matter)
        store = living.open_matter(running.matter_root)
        try:
            return {"findings": living.history(store, actor, matter)}
        finally:
            store.close()

    @app.post("/upkeep", dependencies=guard)
    def upkeep(running: Engine = Depends(engine)) -> dict:
        """Find saved findings that are out of date. Uses no model calls and returns IDs only."""
        running.library = running.library or Library(DATA_ROOT)
        store = living.open_matter(running.matter_root)
        try:
            report = living.upkeep(store, running.library,
                                   lambda i: running.jobs.has_key(f"evidence-{i}"))
            owed = {i: store.get_value(f"intake:{i}")["matter"] for i in report["recheck"]}
            owners = {m: store.get_value(f"last_researcher:{m}") for m in owed.values()}
        finally:
            store.close()
        for intake_id, matter in owed.items():
            running.tell(running.jobs.emit_evidence(intake_id, matter, owners[matter]))
        return report

    # --- questions waiting for a lawyer ----------------------------------------
    @app.get("/reviews", dependencies=guard)
    def reviews(actor_id: str, running: Engine = Depends(engine)) -> dict:
        waiting = []
        for job in running.jobs.waiting_for_review():
            try:
                readable(job["id"], actor_id, running)
            except HTTPException:
                continue
            asked = saved(running, job).get("review") or {}
            waiting.append({"investigation_id": job["id"], "question": asked.get("question"),
                            "claims": asked.get("claims", []), "answer_here": job["review_url"]})
        return {"reviews": waiting}

    @app.post("/investigations/{investigation_id}/review-link", dependencies=guard)
    def review_link(investigation_id: str, body: ReviewLink,
                    running: Engine = Depends(engine)) -> dict:
        address = urlparse(body.url)
        if address.scheme != "http" or address.hostname not in LOCAL_HOSTS:
            raise HTTPException(422, "Only an address on this computer is accepted")
        if not running.jobs.get(investigation_id):
            raise HTTPException(404, "No such investigation")
        running.jobs.review_link(investigation_id, body.url)
        return {"ok": True}

    # --- the comparison: numbers only, never the reference wording ------------
    @app.post("/benchmarks/runs", status_code=202, dependencies=guard)
    def benchmark_start(body: BenchmarkRun, running: Engine = Depends(engine)) -> dict:
        key = f"{body.question_id}-{body.strategy}-{body.profile}"
        if running.benchmarks.get(key, {}).get("status") not in ("queued", "running"):
            running.benchmarks[key] = {"status": "queued"}
            running.queue.put(("benchmark", key, body.model_dump()))
        return {"key": key, "status": running.benchmarks[key]["status"]}

    @app.post("/benchmarks/all", status_code=202, dependencies=guard)
    def benchmark_all(running: Engine = Depends(engine)) -> dict:
        if running.benchmarks.get("all", {}).get("status") not in ("queued", "running"):
            running.benchmarks["all"] = {"status": "queued"}
            running.queue.put(("all benchmarks",))
        return {"key": "all", **running.benchmarks["all"]}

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
