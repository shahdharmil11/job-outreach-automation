"""Run persistence behind a port. Workstream A's full Run entity can replace the adapter later."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from .events import RunEvent
from .models import Run, RunStatus, StoredEvent

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  command TEXT NOT NULL, arg TEXT, model TEXT NOT NULL,
  status TEXT NOT NULL, stop_requested INTEGER NOT NULL DEFAULT 0,
  queued_at TEXT NOT NULL, started_at TEXT, ended_at TEXT,
  session_id TEXT, turns INTEGER, cost_usd REAL, error TEXT, log_path TEXT
);
CREATE TABLE IF NOT EXISTS run_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id INTEGER NOT NULL REFERENCES runs(id),
  kind TEXT NOT NULL, summary TEXT NOT NULL, data TEXT NOT NULL, at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_run_events_run ON run_events(run_id, id);
"""


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class RunStore(Protocol):
    def create_run(self, command: str, arg: str | None, *, model: str) -> Run: ...
    def create_run_if_inactive(self, command: str, arg: str | None, *, model: str) -> Run: ...
    def get_run(self, run_id: int) -> Run | None: ...
    def list_runs(self, limit: int = 50) -> list[Run]: ...
    def claim_next(self) -> Run | None: ...
    def append_event(self, run_id: int, event: RunEvent) -> int: ...
    def events_after(self, run_id: int, after_id: int) -> list[StoredEvent]: ...
    def finish(
        self,
        run_id: int,
        status: RunStatus,
        *,
        turns: int | None,
        cost_usd: float | None,
        session_id: str | None,
        error: str | None,
    ) -> None: ...
    def request_stop(self, run_id: int) -> None: ...
    def stop_requested(self, run_id: int) -> bool: ...
    def set_log_path(self, run_id: int, path: str) -> None: ...
    def fail_stale_running(self) -> int: ...
    def cost_today(self) -> float: ...
    def has_active(self, command: str, arg: str | None = None) -> bool: ...


class SqliteRunStore:
    def __init__(self, path: str | Path = ":memory:") -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        with self._lock:
            self._db.executescript(SCHEMA)

    @staticmethod
    def _run(row: sqlite3.Row) -> Run:
        return Run(
            id=row["id"], command=row["command"], arg=row["arg"], model=row["model"],
            status=RunStatus(row["status"]), queued_at=row["queued_at"],
            started_at=row["started_at"], ended_at=row["ended_at"],
            session_id=row["session_id"], turns=row["turns"], cost_usd=row["cost_usd"],
            error=row["error"], log_path=row["log_path"],
        )  # fmt: skip

    def create_run(self, command: str, arg: str | None, *, model: str) -> Run:
        with self._lock, self._db:
            cur = self._db.execute(
                "INSERT INTO runs(command, arg, model, status, queued_at) VALUES (?,?,?,?,?)",
                (command, arg, model, RunStatus.QUEUED.value, now()),
            )
        run = self.get_run(cur.lastrowid)
        assert run is not None
        return run

    def create_run_if_inactive(self, command: str, arg: str | None, *, model: str) -> Run:
        """Atomic check-and-insert: a double click returns the already queued/running run."""
        with self._lock:
            row = self._db.execute(
                "SELECT id FROM runs WHERE command=? AND COALESCE(arg,'')=? AND status IN (?,?) "
                "ORDER BY id LIMIT 1",
                (command, arg or "", RunStatus.QUEUED.value, RunStatus.RUNNING.value),
            ).fetchone()
            if row:
                existing = self.get_run(row["id"])
                assert existing is not None
                return existing
            return self.create_run(command, arg, model=model)

    def get_run(self, run_id: int) -> Run | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
        return self._run(row) if row else None

    def list_runs(self, limit: int = 50) -> list[Run]:
        with self._lock:
            rows = self._db.execute("SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,))
            return [self._run(r) for r in rows.fetchall()]

    def claim_next(self) -> Run | None:
        with self._lock, self._db:
            row = self._db.execute(
                "SELECT id FROM runs WHERE status=? ORDER BY id LIMIT 1", (RunStatus.QUEUED.value,)
            ).fetchone()
            if row is None:
                return None
            self._db.execute(
                "UPDATE runs SET status=?, started_at=? WHERE id=?",
                (RunStatus.RUNNING.value, now(), row["id"]),
            )
        return self.get_run(row["id"])

    def append_event(self, run_id: int, event: RunEvent) -> int:
        with self._lock, self._db:
            cur = self._db.execute(
                "INSERT INTO run_events(run_id, kind, summary, data, at) VALUES (?,?,?,?,?)",
                (run_id, event.kind, event.summary, json.dumps(event.data), now()),
            )
        return int(cur.lastrowid)

    def events_after(self, run_id: int, after_id: int) -> list[StoredEvent]:
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM run_events WHERE run_id=? AND id>? ORDER BY id", (run_id, after_id)
            ).fetchall()
        return [
            StoredEvent(
                r["id"], r["run_id"], r["kind"], r["summary"], json.loads(r["data"]), r["at"]
            )
            for r in rows
        ]

    def finish(
        self,
        run_id: int,
        status: RunStatus,
        *,
        turns: int | None,
        cost_usd: float | None,
        session_id: str | None,
        error: str | None,
    ) -> None:
        with self._lock, self._db:
            self._db.execute(
                "UPDATE runs SET status=?, ended_at=?, turns=?, cost_usd=?, "
                "session_id=COALESCE(?, session_id), error=? WHERE id=?",
                (status.value, now(), turns, cost_usd, session_id, error, run_id),
            )

    def request_stop(self, run_id: int) -> None:
        with self._lock, self._db:
            cur = self._db.execute(
                "UPDATE runs SET status=?, ended_at=? WHERE id=? AND status=?",
                (RunStatus.STOPPED.value, now(), run_id, RunStatus.QUEUED.value),
            )
            if cur.rowcount == 0:
                self._db.execute(
                    "UPDATE runs SET stop_requested=1 WHERE id=? AND status=?",
                    (run_id, RunStatus.RUNNING.value),
                )

    def stop_requested(self, run_id: int) -> bool:
        with self._lock:
            row = self._db.execute(
                "SELECT stop_requested FROM runs WHERE id=?", (run_id,)
            ).fetchone()
        return bool(row and row["stop_requested"])

    def set_log_path(self, run_id: int, path: str) -> None:
        with self._lock, self._db:
            self._db.execute("UPDATE runs SET log_path=? WHERE id=?", (path, run_id))

    def fail_stale_running(self) -> int:
        with self._lock, self._db:
            cur = self._db.execute(
                "UPDATE runs SET status=?, ended_at=?, error=? WHERE status=?",
                (RunStatus.FAILED.value, now(), "app restarted while run was in progress",
                 RunStatus.RUNNING.value),
            )  # fmt: skip
        return cur.rowcount

    def cost_today(self) -> float:
        today = datetime.now(UTC).date().isoformat()
        with self._lock:
            row = self._db.execute(
                "SELECT COALESCE(SUM(cost_usd), 0) AS c FROM runs WHERE queued_at >= ?", (today,)
            ).fetchone()
        return float(row["c"])

    def has_active(self, command: str, arg: str | None = None) -> bool:
        with self._lock:
            row = self._db.execute(
                "SELECT 1 FROM runs WHERE command=? AND COALESCE(arg,'')=? "
                "AND status IN (?,?) LIMIT 1",
                (command, arg or "", RunStatus.QUEUED.value, RunStatus.RUNNING.value),
            ).fetchone()
        return row is not None
