"""Which investigations exist, their status, and the events waiting to be delivered.

Events carry IDs, a status and a short reason code only, never questions, documents or findings.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from pathlib import Path

from lcf.store import now

OPEN = ("queued", "running", "needs_review", "paused")
SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, actor_id TEXT, matter TEXT,
    visibility TEXT, request_key TEXT, fingerprint TEXT, params TEXT, status TEXT,
    error TEXT DEFAULT '', progress TEXT DEFAULT '[]', created TEXT, updated TEXT,
    resumes INTEGER DEFAULT 0, review_url TEXT DEFAULT '', UNIQUE(actor_id, request_key));
CREATE TABLE IF NOT EXISTS events(event_id INTEGER PRIMARY KEY AUTOINCREMENT, type TEXT,
    investigation_id TEXT, matter TEXT, status TEXT, created TEXT, delivered INTEGER DEFAULT 0,
    actor_id TEXT, reason TEXT DEFAULT '', resumes INTEGER DEFAULT 0);
"""


class Jobs:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), timeout=30, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        for table, column, kind in (("jobs", "resumes", "INTEGER DEFAULT 0"),
                                    ("jobs", "review_url", "TEXT DEFAULT ''"),
                                    ("events", "actor_id", "TEXT"),
                                    ("events", "reason", "TEXT DEFAULT ''"),
                                    ("events", "resumes", "INTEGER DEFAULT 0")):
            if column not in [r["name"] for r in self.db.execute(f"PRAGMA table_info({table})")]:
                self.db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
        self.lock = threading.RLock()

    def close(self) -> None:
        self.db.close()

    def _rows(self, sql: str, *args) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args).fetchall()]

    def _write(self, sql: str, *args) -> int:
        with self.lock, self.db:
            return self.db.execute(sql, args).lastrowid

    def get(self, investigation_id: str) -> dict | None:
        rows = self._rows("SELECT * FROM jobs WHERE id=?", investigation_id)
        return rows[0] if rows else None

    def create(self, *, actor_id: str, matter: str, visibility: list, request_key: str | None,
               fingerprint: str, params: dict) -> tuple[dict, bool]:
        """Return (job, is_new). The same request never starts a second run."""
        with self.lock:
            same = None
            if request_key:
                same = self._rows("SELECT * FROM jobs WHERE actor_id=? AND request_key=?",
                                  actor_id, request_key)
                if same and same[0]["fingerprint"] != fingerprint:
                    raise ValueError("That request_key was already used for a different request")
            # Pressing the button twice, each time with a new key, must not queue a second run.
            same = same or self._rows(
                f"SELECT * FROM jobs WHERE fingerprint=? AND status IN {OPEN}", fingerprint)
            if same:
                return same[0], False
            investigation_id = uuid.uuid4().hex
            self._write(
                "INSERT INTO jobs(id,actor_id,matter,visibility,request_key,fingerprint,params,"
                "status,created,updated) VALUES(?,?,?,?,?,?,?,'queued',?,?)",
                investigation_id, actor_id, matter, json.dumps(visibility), request_key,
                fingerprint, json.dumps(params), now(), now())
            return self.get(investigation_id), True

    def claim(self, investigation_id: str, expected: tuple, status: str) -> bool:
        """Change status only from an expected one, so two callers cannot both act."""
        with self.lock, self.db:
            marks = ",".join("?" * len(expected))
            return self.db.execute(
                f"UPDATE jobs SET status=?, error='', updated=? WHERE id=? AND status IN ({marks})",
                (status, now(), investigation_id, *expected)).rowcount == 1

    def set(self, investigation_id: str, status: str, error: str = "") -> None:
        """A run someone stopped stays stopped."""
        self._write("UPDATE jobs SET status=?, error=?, updated=? WHERE id=? "
                    "AND status<>'stopped'",
                    status, error[:300], now(), investigation_id)

    def resumed(self, investigation_id: str) -> None:
        self._write("UPDATE jobs SET resumes=resumes+1 WHERE id=?", investigation_id)

    def progress(self, investigation_id: str, text: str) -> None:
        with self.lock:
            steps = json.loads(self.get(investigation_id)["progress"])
            self._write("UPDATE jobs SET progress=?, updated=? WHERE id=?",
                        json.dumps((steps + [text])[-60:]), now(), investigation_id)

    def stopped_by_restart(self) -> list[dict]:
        """A run that was in progress when the server stopped can be resumed."""
        rows = self._rows("SELECT * FROM jobs WHERE status IN ('running','queued')")
        for row in rows:
            self.set(row["id"], "paused", "The server restarted during this run")
        return rows

    # --- events ---------------------------------------------------------------
    def emit(self, kind: str, job: dict, status: str, reason: str = "") -> dict:
        job = self.get(job["id"])
        event_id = self._write(
            "INSERT INTO events(type,investigation_id,matter,status,created,actor_id,reason,"
            "resumes) VALUES(?,?,?,?,?,?,?,?)", kind, job["id"], job["matter"], status, now(),
            job["actor_id"], reason, job["resumes"])
        return self._rows("SELECT * FROM events WHERE event_id=?", event_id)[0]

    def emit_evidence(self, intake_id: str, matter: str, actor_id: str) -> dict:
        """New documents were stored. investigation_id holds the intake's ID here."""
        event_id = self._write(
            "INSERT INTO events(type,investigation_id,matter,status,created,actor_id)"
            " VALUES('evidence.stored',?,?,'stored',?,?)", intake_id, matter, now(), actor_id)
        return self._rows("SELECT * FROM events WHERE event_id=?", event_id)[0]

    def recent(self, limit: int = 50) -> list[dict]:
        return self._rows("SELECT * FROM jobs ORDER BY created DESC, rowid DESC LIMIT ?", limit)

    def has_key(self, request_key: str) -> bool:
        return bool(self._rows("SELECT id FROM jobs WHERE request_key=?", request_key))

    def waiting_for_review(self) -> list[dict]:
        return self._rows("SELECT * FROM jobs WHERE status='needs_review' ORDER BY updated")

    def review_link(self, investigation_id: str, url: str) -> None:
        self._write("UPDATE jobs SET review_url=? WHERE id=?", url, investigation_id)

    def undelivered(self) -> list[dict]:
        return self._rows("SELECT * FROM events WHERE delivered=0 ORDER BY event_id")

    def delivered(self, event_id: int) -> bool:
        with self.lock, self.db:
            return self.db.execute("UPDATE events SET delivered=1 WHERE event_id=?",
                                   (event_id,)).rowcount == 1
