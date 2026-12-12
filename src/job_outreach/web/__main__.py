"""`uv run job-outreach-web [--fake]`: start the local app and its run worker."""

from __future__ import annotations

import argparse
import os
import shutil
from pathlib import Path

import uvicorn

from job_outreach.runs.runner import AgentRunner, ClaudeCliRunner, FakeRunner
from job_outreach.runs.store import SqliteRunStore
from job_outreach.runs.worker import RunWorker
from job_outreach.store import Repo
from job_outreach.web.app import create_app


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Local job-outreach app")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--data-dir", default="data", help="git-ignored folder for runs.db and logs")
    p.add_argument("--repo-root", default=".", help="folder claude runs in (the repo)")
    p.add_argument("--claude-bin", default=shutil.which("claude") or "claude")
    p.add_argument("--fake", action="store_true", help="scripted fake agent, spends no usage")
    args = p.parse_args(argv)

    data = Path(args.data_dir)
    store = SqliteRunStore(data / "runs.db")
    runner: AgentRunner = (
        FakeRunner() if args.fake else ClaudeCliRunner(args.claude_bin, cwd=args.repo_root)
    )
    repo = Repo.open(os.environ.get("OUTREACH_DB") or data / "outreach.db")
    worker = RunWorker(store, runner, log_dir=data / "runs")
    worker.start()
    try:
        # Always loopback: runs can use the signed-in Chrome, never expose this.
        uvicorn.run(
            create_app(store, repo=repo), host="127.0.0.1", port=args.port, log_level="info"
        )
    finally:
        worker.shutdown()
        repo.close()


if __name__ == "__main__":
    main()
