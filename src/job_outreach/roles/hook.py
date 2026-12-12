"""PreToolUse hook: while `/collect-roles` runs, Chrome may only navigate within jobright.ai.

The app starts each run with OUTREACH_COMMAND set to the command name (see runs/runner.py), so
this applies to collection runs only; research may visit LinkedIn and other sites. Anything that
is not a clean https URL on jobright.ai (or a subdomain) is refused. Exit 2 blocks the call and
the reason is shown to Claude. Chrome is the user's signed-in browser, so this is a hard fence.
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any
from urllib.parse import urlsplit

ALLOWED_HOST = "jobright.ai"
RESTRICTED = frozenset({"collect-roles"})
_HISTORY = frozenset({"reload", "back", "forward"})  # stay on the current, already-checked page


def _reason(url: object) -> str:
    return f"Blocked: collecting roles may only open https://{ALLOWED_HOST} pages, not {url!r}."


def decide(event: dict[str, Any], command: str | None) -> tuple[bool, str]:
    if command not in RESTRICTED:
        return True, ""
    inp = event.get("tool_input") or {}
    url = inp.get("url")
    if not url:
        if str(event.get("tool_name", "")).endswith("new_page"):
            return False, _reason(url)
        return (inp.get("type") in _HISTORY), _reason(url)
    try:
        parts = urlsplit(str(url).strip())
        host = (parts.hostname or "").lower()
        port = parts.port
    except ValueError:
        return False, _reason(url)
    on_site = host == ALLOWED_HOST or host.endswith("." + ALLOWED_HOST)
    if parts.scheme.lower() == "https" and on_site and port in (None, 443) and not parts.username:
        return True, ""
    return False, _reason(url)


def main() -> None:
    ok, reason = decide(json.load(sys.stdin), os.environ.get("OUTREACH_COMMAND"))
    if not ok:
        print(reason, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
