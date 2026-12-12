"""PreToolUse hook: every linkedin.com page load by the browser MCP spends one page view.

Wired in `.claude/settings.json`. Reads the hook event on stdin; exit 2 blocks the call and the
reason on stderr is shown to Claude. Non-LinkedIn URLs are free.
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any
from urllib.parse import urlsplit

from job_outreach.research.guard import ViewGuard


def _is_linkedin(host: str | None) -> bool:
    host = (host or "").lower()
    return host == "linkedin.com" or host.endswith(".linkedin.com")


def decide(event: dict[str, Any], guard: ViewGuard) -> tuple[bool, str]:
    inp = event.get("tool_input") or {}
    url = inp.get("url")
    if url:
        try:
            host = urlsplit(str(url)).hostname
        except ValueError:
            host = None
        if host and not _is_linkedin(host):
            return True, ""
    # LinkedIn url, or no url at all (reload/back/forward, blank new tab): count it to fail closed.
    if guard.reserve(1) == 0:
        left = guard.remaining()
        return False, (
            "LinkedIn page-view budget spent "
            f"(left today {left['day']}, this week {left['week']}). "
            "Stop researching and report this."
        )
    return True, ""


def main() -> None:
    event = json.load(sys.stdin)
    guard = ViewGuard(os.environ.get("RESEARCH_DB", "data/research.db"))
    ok, reason = decide(event, guard)
    if not ok:
        print(reason, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
