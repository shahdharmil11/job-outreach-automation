"""Run domain types (a run = one headless Claude Code invocation started from a button)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    STOPPED = "stopped"

    @property
    def terminal(self) -> bool:
        return self in (RunStatus.DONE, RunStatus.FAILED, RunStatus.STOPPED)


@dataclass(frozen=True)
class Run:
    id: int
    command: str
    arg: str | None
    model: str
    status: RunStatus
    queued_at: str
    started_at: str | None = None
    ended_at: str | None = None
    session_id: str | None = None
    turns: int | None = None
    cost_usd: float | None = None
    error: str | None = None
    log_path: str | None = None

    @property
    def prompt(self) -> str:
        return f"/{self.command}" + (f" {self.arg}" if self.arg else "")


@dataclass(frozen=True)
class StoredEvent:
    id: int
    run_id: int
    kind: str
    summary: str
    data: dict[str, Any]
    at: str
