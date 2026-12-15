"""`uv run job-outreach-web [--fake]`: start the local app and its run worker."""

from __future__ import annotations

import argparse
import os
import shutil
from pathlib import Path

import uvicorn

from job_outreach.browser.launch import ChromeUnavailable, ensure_chrome
from job_outreach.daily.runner import DailyRunner, make_drafts
from job_outreach.outbox.gmail import FakeMailClient, GmailClient
from job_outreach.outbox.service import OutboxService, SendJournal
from job_outreach.outbox.settings import load_settings
from job_outreach.roles.runner import CollectRunner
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
    p.add_argument("--token-dir", default="secrets/gmail", help="per-sender Gmail token files")
    p.add_argument("--fake", action="store_true", help="scripted fake agent, spends no usage")
    args = p.parse_args(argv)

    data = Path(args.data_dir)
    store = SqliteRunStore(data / "runs.db")
    repo = Repo.open(os.environ.get("OUTREACH_DB", data / "outreach.db"))

    def open_chrome() -> bool:
        return ensure_chrome(data / "chrome-profile")

    runner: AgentRunner = (
        FakeRunner()
        if args.fake
        else CollectRunner(
            ClaudeCliRunner(args.claude_bin, cwd=args.repo_root, ensure_browser=open_chrome),
            repo,
            open_chrome,
        )
    )
    if not args.fake:
        try:
            open_chrome()
        except ChromeUnavailable as exc:
            print(f"warning: {exc}; collecting roles will retry")
    settings_path = data / "outbox-settings.json"
    token_dir = Path(args.token_dir)
    outbox = OutboxService(
        repo,
        lambda: load_settings(settings_path),  # re-read each use, so Settings edits apply at once
        FakeMailClient() if args.fake else GmailClient(token_dir),
        journal=SendJournal(data / "send-journal.jsonl"),
    )
    # /daily = collect, research, patterns, then drafts (never sends); other commands pass through
    worker = RunWorker(
        store,
        DailyRunner(runner, repo, lambda: make_drafts(outbox)),
        log_dir=data / "runs",
    )
    worker.start()
    try:
        # Always loopback: runs can use the signed-in Chrome, never expose this.
        uvicorn.run(
            create_app(
                store,
                repo=repo,
                outbox=outbox,
                settings_path=settings_path,
                token_dir=token_dir,
                demo=args.fake,
            ),
            host="127.0.0.1",
            port=args.port,
            log_level="info",
        )
    finally:
        worker.shutdown()
        repo.close()


if __name__ == "__main__":
    main()
