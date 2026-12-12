"""The one-click daily run: collect roles, research, email patterns, drafts. It never sends.

`DailyRunner` wraps the real runner. A `daily` run is a fixed sequence of ordinary child runs
(each with its own tool allow-list and per-run budget from the command registry) plus one pure
Python step that writes drafts. Sending is not in `DAILY_STEPS`, so no daily run can send.
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Callable
from typing import Any

from job_outreach.daily.plan import DEFAULT_LIMIT, plan_daily
from job_outreach.runs.commands import get_command
from job_outreach.runs.models import Run
from job_outreach.runs.runner import AgentRunner, RunResult
from job_outreach.store import Repo

DAILY_STEPS = ("collect-roles", "research", "find-pattern")  # the only commands /daily may start


class DailyRunner:
    def __init__(
        self,
        inner: AgentRunner,
        repo: Repo,
        make_drafts: Callable[[], Any],  # returns an object with .created / .skipped lists
        limit: int = DEFAULT_LIMIT,
    ) -> None:
        self.inner, self.repo, self.make_drafts, self.limit = inner, repo, make_drafts, limit

    def run(
        self, run: Run, emit: Callable[[str], None], should_stop: Callable[[], bool]
    ) -> RunResult:
        if run.command != "daily":
            return self.inner.run(run, emit, should_stop)
        return _Pipeline(self, run, emit, should_stop).execute()


class _Pipeline:
    def __init__(self, owner, run, emit, should_stop) -> None:
        self.o, self.run, self.emit, self.should_stop = owner, run, emit, should_stop
        self.budget = get_command("daily").max_budget_usd
        self.cost, self.turns = 0.0, 0
        self.ok: list[str] = []
        self.failed: list[str] = []
        self.child_error: dict[str, bool] = {}

    # --- output ----------------------------------------------------------------------------

    def say(self, text: str) -> None:
        self.emit(
            json.dumps(
                {"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}}
            )
        )

    def _child_emit(self, line: str) -> None:
        try:
            obj = json.loads(line)
        except ValueError:
            self.emit(line)
            return
        kind = obj.get("type") if isinstance(obj, dict) else None
        if kind == "result":
            self.cost += float(obj.get("total_cost_usd") or 0.0)
            self.turns += int(obj.get("num_turns") or 0)
            self._last = obj
        elif kind == "system" and obj.get("subtype") == "init":
            return  # one init for the whole daily run
        else:
            self.emit(line)

    # --- steps -----------------------------------------------------------------------------

    def _step(self, n: int, total: int, command: str, arg: str | None) -> RunResult | None:
        label = f"{command} {arg}" if arg else command
        self.say(f"Step {n}/{total}: {label}")
        child = dataclasses.replace(
            self.run, command=command, arg=arg, model=get_command(command).model
        )
        self._last = None
        result = self.o.inner.run(child, self._child_emit, self.should_stop)
        if result.stopped:
            return result
        last = self._last
        bad = result.exit_code != 0 and last is None
        bad = bad or bool(last and last.get("is_error"))
        (self.failed if bad else self.ok).append(label)
        if bad:
            why = (last or {}).get("result") or result.stderr_tail or f"exit {result.exit_code}"
            self.say(f"{label} failed: {str(why)[:200]}")
        return None

    def execute(self) -> RunResult:
        self.emit(
            json.dumps({"type": "system", "subtype": "init", "session_id": f"daily-{self.run.id}"})
        )
        notes: list[str] = []
        try:
            stopped = self._run_steps(notes)
        except Exception as exc:
            stopped = None
            notes.append(f"planning failed: {exc}")
        if stopped:
            self._emit_result(f"stopped; {len(self.ok)} steps ok", is_error=False)
            return stopped
        drafts = "drafts skipped"
        try:
            report = self.o.make_drafts()
            drafts = f"{len(report.created)} drafts created, {len(report.skipped)} skipped"
        except Exception as exc:
            notes.append(f"drafts failed: {exc}")
        parts = [
            f"{len(self.ok)} steps ok" + (f", {len(self.failed)} failed" if self.failed else ""),
            drafts,
            *[f"{f} failed" for f in self.failed],
            *notes,
        ]
        all_failed = bool(self.failed) and not self.ok
        self._emit_result("; ".join(parts), is_error=all_failed)
        return RunResult(exit_code=0)

    def _emit_result(self, text: str, *, is_error: bool) -> None:
        self.emit(
            json.dumps(
                {
                    "type": "result",
                    "subtype": "error" if is_error else "success",
                    "is_error": is_error,
                    "result": text + ". Nothing was sent.",
                    "total_cost_usd": round(self.cost, 4),
                    "num_turns": self.turns,
                    "session_id": f"daily-{self.run.id}",
                }
            )
        )

    def _run_steps(self, notes: list[str]) -> RunResult | None:
        steps: list[tuple[str, str | None]] = [("collect-roles", None)]
        n = 0
        planned = False
        while True:
            if self.should_stop():
                return RunResult(exit_code=-15, stopped=True)
            if n >= len(steps):
                if planned:
                    return None
                planned = True  # plan after collecting, so fresh roles are included
                steps += list(plan_daily(self.o.repo, self.o.limit).steps())
                if n >= len(steps):
                    return None
            command, arg = steps[n]
            if self.cost + get_command(command).max_budget_usd > self.budget:
                notes.append(
                    f"run budget ${self.budget:.0f} reached, {len(steps) - n} steps skipped"
                )
                return None
            n += 1
            stopped = self._step(n, len(steps), command, arg)
            if stopped:
                return stopped


def make_drafts(box) -> Any:
    """Step-0 drafts for approved contacts plus follow-up drafts that are due. Never approves."""
    first, due = box.create_drafts(), box.create_followups()
    return type("Drafts", (), {"created": first.created + due.created,
                               "skipped": first.skipped + due.skipped})()  # fmt: skip
