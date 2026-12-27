"""Durable state in one SQLite file.

Everything the agent needs after a restart is here: document versions, the
workspace, approvals, the ledger of committed actions, the conversation and the
trace. An action's effect and its ledger row are saved in one transaction.
"""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .policy import Actor, authority

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents(
  seq INTEGER PRIMARY KEY AUTOINCREMENT, doc_id TEXT, version TEXT, org TEXT,
  matter TEXT, visibility TEXT, kind TEXT, text TEXT, supersedes TEXT,
  UNIQUE(doc_id, version));
CREATE TABLE IF NOT EXISTS records(
  area TEXT, record_id TEXT, org TEXT, matter TEXT, visibility TEXT,
  value TEXT, sources TEXT, updated_at TEXT, PRIMARY KEY(area, org, matter, record_id));
CREATE TABLE IF NOT EXISTS record_history(
  seq INTEGER PRIMARY KEY AUTOINCREMENT, area TEXT, record_id TEXT,
  old_value TEXT, old_sources TEXT, replaced_at TEXT, org TEXT, matter TEXT);
CREATE TABLE IF NOT EXISTS approvals(
  approval_id TEXT PRIMARY KEY, org TEXT, matter TEXT, body TEXT);
CREATE TABLE IF NOT EXISTS proposals(
  proposal_id INTEGER PRIMARY KEY AUTOINCREMENT, org TEXT, matter TEXT, body TEXT);
CREATE TABLE IF NOT EXISTS ledger(
  action_id TEXT PRIMARY KEY, org TEXT, matter TEXT, operation TEXT, payload TEXT,
  approval_id TEXT, actor_id TEXT, committed_at TEXT);
CREATE TABLE IF NOT EXISTS messages(
  seq INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, body TEXT);
CREATE TABLE IF NOT EXISTS notifications(
  seq INTEGER PRIMARY KEY AUTOINCREMENT, body TEXT, delivered INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS trace(
  seq INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, type TEXT, body TEXT);
CREATE TABLE IF NOT EXISTS model_calls(
  seq INTEGER PRIMARY KEY AUTOINCREMENT, model TEXT, status TEXT,
  input_tokens INTEGER, output_tokens INTEGER, seconds REAL);
CREATE TABLE IF NOT EXISTS values_kv(name TEXT PRIMARY KEY, body TEXT);
"""

AREAS = ("memory", "tasks", "calendar", "artifacts", "outbox")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class Store:
    def __init__(self, path: Path | str):
        # LangChain runs steps on worker threads, one at a time (tools are serialised).
        self.db = sqlite3.connect(str(path), timeout=30, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self._upgrade()

    def _upgrade(self) -> None:
        """Older databases shared record names between matters. Give each matter its own."""
        columns = {r["name"]: r["pk"] for r in self.db.execute("PRAGMA table_info(records)")}
        if columns["matter"]:
            return
        table = SCHEMA[SCHEMA.index("CREATE TABLE IF NOT EXISTS records("):]
        self.db.executescript(f"""BEGIN;
            ALTER TABLE record_history ADD COLUMN org TEXT;
            ALTER TABLE record_history ADD COLUMN matter TEXT;
            UPDATE record_history SET (org, matter) = (SELECT org, matter FROM records AS r
                WHERE r.area=record_history.area AND r.record_id=record_history.record_id);
            ALTER TABLE records RENAME TO records_old;
            {table[:table.index(";") + 1]}
            INSERT INTO records SELECT * FROM records_old ORDER BY rowid;
            DROP TABLE records_old;
            COMMIT;""")

    def close(self) -> None:
        self.db.close()

    def wipe(self) -> None:
        """Clear everything. Deleting the file fails on Windows while it is open."""
        tables = ("documents", "records", "record_history", "approvals", "proposals", "ledger",
                  "messages", "notifications", "trace", "model_calls", "values_kv")
        with self.db:
            for table in tables:
                self.db.execute(f"DELETE FROM {table}")

    # --- documents -------------------------------------------------------
    def add_document(self, *, doc_id: str, text: str, org: str, matter: str,
                     version: str = "v1", visibility: str = "matter_shared",
                     kind: str = "document", supersedes: str | None = None) -> None:
        with self.db:
            self.db.execute(
                "INSERT INTO documents(doc_id,version,org,matter,visibility,kind,text,supersedes)"
                " VALUES(?,?,?,?,?,?,?,?)",
                (doc_id, version, org, matter, visibility, kind, text, supersedes))

    def documents(self, actor: Actor) -> list[dict]:
        """Every version the actor may read, oldest first."""
        rows = self.db.execute("SELECT * FROM documents ORDER BY seq")
        return [dict(r) for r in rows if actor.can_read(dict(r))]

    def document(self, doc_id: str, version: str | None = None) -> dict | None:
        sql = "SELECT * FROM documents WHERE doc_id=?"
        args = [doc_id]
        if version:
            sql += " AND version=?"
            args.append(version)
        row = self.db.execute(sql + " ORDER BY seq DESC LIMIT 1", args).fetchone()
        return dict(row) if row else None

    def last_document(self) -> int:
        return self.db.execute("SELECT COALESCE(MAX(seq), 0) FROM documents").fetchone()[0]

    def superseded_by(self, doc: dict, actor: Actor | None = None) -> str | None:
        """Return the document that replaced this one, or None if it is current.

        A newer version of the same document always replaces the older one. A
        different document replaces it only by naming it, and only when it has
        at least the same authority, so an email cannot cancel a court order.
        """
        later = self.db.execute(
            "SELECT * FROM documents WHERE seq>? AND org=? AND matter=? ORDER BY seq",
            (doc["seq"], doc["org"], doc["matter"]))
        for row in later:
            hidden = actor is not None and not actor.can_read(dict(row))
            name = "a document you cannot access" if hidden else f"{row['doc_id']}:{row['version']}"
            if row["doc_id"] == doc["doc_id"]:
                return name
            names_it = re.search(
                rf"\bsupersedes\s+{re.escape(doc['doc_id'])}(?![\w-])", row["text"], re.I)
            if names_it and authority(row["kind"]) >= authority(doc["kind"]):
                return name
        return None

    # --- workspace records -------------------------------------------------
    def put(self, area: str, record_id: str, value, *, org: str, matter: str,
            visibility: str = "team_internal", sources: list | None = None) -> None:
        with self.db:
            self._put(area, record_id, value, org, matter, visibility, sources)

    def _put(self, area, record_id, value, org, matter, visibility, sources) -> None:
        old = self.record_owner(area, record_id, org, matter)
        if old:
            self.db.execute(
                "INSERT INTO record_history(area,record_id,old_value,old_sources,replaced_at,org,"
                "matter) VALUES(?,?,?,?,?,?,?)",
                (area, record_id, old["value"], old["sources"], now(), org, matter))
        self.db.execute(
            "INSERT OR REPLACE INTO records VALUES(?,?,?,?,?,?,?,?)",
            (area, record_id, org, matter, visibility, json.dumps(value),
             json.dumps(sources or []), now()))

    def records(self, area: str, actor: Actor | None = None) -> dict[str, dict]:
        """Records in insertion order. Pass an actor to apply permissions.

        Each matter has its own names. Where a view spans two matters that use the same
        name, the later matter's record is listed as org/matter/name.
        """
        rows = [dict(r) for r in self.db.execute(
            "SELECT * FROM records WHERE area=? ORDER BY rowid", (area,))]
        rows = [r for r in rows if actor is None or actor.can_read(r)]
        first: dict[str, tuple] = {}
        for item in rows:
            where = (item["org"], item["matter"])
            first[item["record_id"]] = min(first.get(item["record_id"], where), where)
        found = {}
        for item in rows:
            item["value"] = json.loads(item["value"])
            item["sources"] = json.loads(item["sources"])
            name = item["record_id"]
            if (item["org"], item["matter"]) != first[name]:
                name = f"{item['org']}/{item['matter']}/{name}"
            found[name] = item
        return found

    def record_owner(self, area: str, record_id: str, org: str, matter: str) -> dict | None:
        row = self.db.execute("SELECT * FROM records WHERE area=? AND record_id=? AND org=? AND "
                              "matter=?", (area, record_id, org, matter)).fetchone()
        return dict(row) if row else None

    # --- approvals, proposals and committed actions -------------------------
    def add_approval(self, approval_id: str, body: dict, *, org: str, matter: str) -> None:
        # Remember what had arrived when this was approved. Recording the same approval
        # again must not make it look newer than it is.
        row = self.db.execute("SELECT body FROM approvals WHERE approval_id=?",
                              (approval_id,)).fetchone()
        if row is None or json.loads(row["body"]) != body:
            self.set_value(f"seen:{approval_id}", self.last_document())
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO approvals VALUES(?,?,?,?)",
                            (approval_id, org, matter, json.dumps(body)))

    def approvals(self, actor: Actor) -> dict[str, dict]:
        rows = self.db.execute("SELECT * FROM approvals ORDER BY rowid")
        return {r["approval_id"]: body for r in rows
                if actor.can_see_actions(r["org"], r["matter"])
                and self._cleared(actor, body := json.loads(r["body"]))}

    def approval_scope(self, approval_id: str) -> tuple[str, str] | None:
        row = self.db.execute("SELECT org,matter FROM approvals WHERE approval_id=?",
                              (approval_id,)).fetchone()
        return (row["org"], row["matter"]) if row else None

    def add_proposal(self, body: dict, *, org: str, matter: str) -> int:
        with self.db:
            return self.db.execute(
                "INSERT INTO proposals(org,matter,body) VALUES(?,?,?)",
                (org, matter, json.dumps(body))).lastrowid

    def set_proposal_status(self, proposal_id: int, status: str, why: str) -> None:
        """Proposals are never deleted, so the history stays readable."""
        with self.db:
            row = self.db.execute("SELECT body FROM proposals WHERE proposal_id=?",
                                  (proposal_id,)).fetchone()
            body = {**json.loads(row["body"]), "status": status, "why": why}
            self.db.execute("UPDATE proposals SET body=? WHERE proposal_id=?",
                            (json.dumps(body), proposal_id))

    def proposals(self, actor: Actor) -> list[dict]:
        rows = self.db.execute("SELECT * FROM proposals ORDER BY proposal_id")
        return [{"proposal_id": r["proposal_id"], **body} for r in rows
                if actor.can_see_actions(r["org"], r["matter"])
                and self._cleared(actor, body := json.loads(r["body"]))]

    @staticmethod
    def _cleared(actor: Actor, body: dict) -> bool:
        return body.get("visibility", "team_internal") in actor.allowed_visibility

    def proposal_scope(self, proposal_id: int) -> tuple[str, str] | None:
        row = self.db.execute("SELECT org,matter FROM proposals WHERE proposal_id=?",
                              (proposal_id,)).fetchone()
        return (row["org"], row["matter"]) if row else None

    def ledger(self) -> list[dict]:
        return [{**dict(r), "payload": json.loads(r["payload"])}
                for r in self.db.execute("SELECT * FROM ledger ORDER BY rowid")]

    def committed(self, action_id: str) -> dict | None:
        return next((e for e in self.ledger() if e["action_id"] == action_id), None)

    def commit_action(self, *, action_id: str, operation: str, payload: dict,
                      approval_id: str, actor: Actor, org: str, matter: str,
                      area: str, value, sources: list, visibility: str = "team_internal",
                      record_id: str | None = None) -> None:
        """Save the effect and its ledger row together, or save neither."""
        with self.db:
            self.db.execute("INSERT INTO ledger VALUES(?,?,?,?,?,?,?,?)",
                            (action_id, org, matter, operation, json.dumps(payload),
                             approval_id, actor.actor_id, now()))
            self._put(area, record_id or action_id, value, org, matter, visibility, sources)

    # --- conversation, notifications, trace and usage ------------------------
    def add_message(self, run_id: str, message: dict) -> None:
        with self.db:
            self.db.execute("INSERT INTO messages(run_id,body) VALUES(?,?)",
                            (run_id, json.dumps(message)))

    def messages(self, run_id: str | None = None) -> list[dict]:
        if run_id is None:
            rows = self.db.execute("SELECT body FROM messages ORDER BY seq")
        else:
            rows = self.db.execute("SELECT body FROM messages WHERE run_id=? ORDER BY seq",
                                   (run_id,))
        return [json.loads(r["body"]) for r in rows]

    def notify(self, text: str) -> None:
        with self.db:
            self.db.execute("INSERT INTO notifications(body) VALUES(?)", (text,))

    def take_notifications(self) -> list[str]:
        with self.db:
            rows = self.db.execute(
                "SELECT seq,body FROM notifications WHERE delivered=0 ORDER BY seq").fetchall()
            self.db.execute("UPDATE notifications SET delivered=1")
        return [r["body"] for r in rows]

    def has_notifications(self) -> bool:
        return self.db.execute(
            "SELECT 1 FROM notifications WHERE delivered=0").fetchone() is not None

    def log(self, event_type: str, **body) -> None:
        with self.db:
            self.db.execute("INSERT INTO trace(at,type,body) VALUES(?,?,?)",
                            (now(), event_type, json.dumps(body, default=str)))

    def trace(self, after: int = 0) -> list[dict]:
        return [{"seq": r["seq"], "at": r["at"], "type": r["type"], **json.loads(r["body"])}
                for r in self.db.execute("SELECT * FROM trace WHERE seq>? ORDER BY seq", (after,))]

    def last_event(self) -> int:
        return self.db.execute("SELECT COALESCE(MAX(seq), 0) FROM trace").fetchone()[0]

    def count_model_call(self, model: str, status: str, input_tokens: int | None,
                         output_tokens: int | None, seconds: float) -> None:
        with self.db:
            self.db.execute(
                "INSERT INTO model_calls(model,status,input_tokens,output_tokens,seconds)"
                " VALUES(?,?,?,?,?)", (model, status, input_tokens, output_tokens, seconds))

    def usage(self) -> dict:
        row = self.db.execute(
            "SELECT COUNT(*) n, SUM(input_tokens) i, SUM(output_tokens) o,"
            " SUM(status!='ok') failed FROM model_calls").fetchone()
        tools = self.db.execute("SELECT COUNT(*) n FROM trace WHERE type='tool_call'").fetchone()
        return {"model_calls": row["n"], "failed_model_calls": row["failed"] or 0,
                "tool_calls": tools["n"], "input_tokens": row["i"], "output_tokens": row["o"]}

    def set_value(self, name: str, body) -> None:
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO values_kv VALUES(?,?)",
                            (name, json.dumps(body)))

    def get_value(self, name: str, default=None):
        row = self.db.execute("SELECT body FROM values_kv WHERE name=?", (name,)).fetchone()
        return json.loads(row["body"]) if row else default
