"""Runs `collect-roles` in plain Python, so the most frequent step costs no Claude usage."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from job_outreach.roles.ingest import ingest_roles
from job_outreach.roles.jobright import collect
from job_outreach.runs.models import Run
from job_outreach.runs.runner import AgentRunner, RunResult
from job_outreach.store import Repo


def summarize(report: dict[str, Any], total: int) -> str:
    text = (
        f"{total} roles read: {report['created']} new, {report['updated']} updated, "
        f"{report['unchanged']} unchanged, {report['skipped']} older than 24 hours"
    )
    if report["errors"]:
        text += f"; {len(report['errors'])} could not be saved ({report['errors'][0]})"
    return text


class CollectRunner:
    """Handles `collect-roles`; every other command goes to the wrapped runner."""

    def __init__(
        self,
        inner: AgentRunner,
        repo: Repo,
        ensure_browser: Callable[[], object],
        read: Callable[[Callable[[str], None]], list[dict[str, Any]]] = collect,
    ) -> None:
        self.inner, self.repo, self.ensure_browser, self.read = inner, repo, ensure_browser, read

    def run(
        self, run: Run, emit: Callable[[str], None], should_stop: Callable[[], bool]
    ) -> RunResult:
        if run.command != "collect-roles":
            return self.inner.run(run, emit, should_stop)

        def say(text: str) -> None:
            block = {"content": [{"type": "text", "text": text}]}
            emit(json.dumps({"type": "assistant", "message": block}))

        emit(
            json.dumps(
                {"type": "system", "subtype": "init", "session_id": f"collect-{run.id}",
                 "model": "no model, plain Python"}
            )
        )  # fmt: skip
        error = ""
        try:
            self.ensure_browser()
            raws = self.read(say)
            if not raws:
                error = "Jobright showed no roles; check the filters on its Recommended page"
            else:
                text = summarize(ingest_roles(self.repo, raws).to_dict(), len(raws))
        except RuntimeError as exc:  # signed out, Chrome closed, page did not load
            error = str(exc)
        emit(
            json.dumps(
                {
                    "type": "result",
                    "subtype": "error" if error else "success",
                    "is_error": bool(error),
                    "result": error or text,
                    "total_cost_usd": 0.0,
                    "num_turns": 0,
                    "session_id": f"collect-{run.id}",
                }
            )
        )
        return RunResult(exit_code=0)
