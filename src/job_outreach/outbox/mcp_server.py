"""`outbox` MCP: what Claude in Chrome may do about sending. Nothing else.

It can read the approved LinkedIn rows that fit today's caps, and record one as sent after it has
actually been sent. It cannot approve, edit or create anything, and it never touches email.
Run: `uv run python -m job_outreach.outbox.mcp_server` (env OUTREACH_DB, OUTBOX_SETTINGS).
"""

from __future__ import annotations

import functools
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from job_outreach.models import ValidationError, to_dict
from job_outreach.outbox.gmail import FakeMailClient
from job_outreach.outbox.service import OutboxService, SendJournal
from job_outreach.outbox.settings import load_settings
from job_outreach.store import IllegalTransition, Repo

INSTRUCTIONS = (
    "Sending queue for LinkedIn only. Call linkedin_queue, send each item exactly as written in "
    "the signed-in browser, then call mark_linkedin_sent for that key right after it is sent. "
    "Never send an item that is not in the queue. Stop on any login wall or CAPTCHA."
)


def guarded(fn: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            return fn(*args, **kwargs)
        except (ValidationError, IllegalTransition) as exc:
            raise ToolError(str(exc)) from exc

    return wrapper


def build_server(box: OutboxService) -> MCPServer:
    mcp = MCPServer("outbox", instructions=INSTRUCTIONS)

    @mcp.tool()
    @guarded
    def linkedin_queue() -> dict[str, Any]:
        """Approved LinkedIn invites/DMs that may be sent now (empty outside the send window or
        once today's or this week's cap is used). Send each item's `text` to its `linkedin_url`."""
        return box.linkedin_queue()

    @mcp.tool()
    @guarded
    def mark_linkedin_sent(key: str) -> dict[str, Any]:
        """Record that an approved LinkedIn message was just sent. Refused unless approved and
        within the daily and weekly caps."""
        return to_dict(box.mark_linkedin_sent(key))

    return mcp


def main() -> None:
    repo = Repo.open(os.environ.get("OUTREACH_DB", "data/outreach.db"))
    settings_path = Path(os.environ.get("OUTBOX_SETTINGS", "data/outbox-settings.json"))
    box = OutboxService(
        repo,
        lambda: load_settings(settings_path),
        FakeMailClient(),  # LinkedIn only: this server never sends email
        journal=SendJournal("data/send-journal.jsonl"),
    )
    build_server(box).run()


if __name__ == "__main__":
    main()
