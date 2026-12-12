"""PreToolUse hook: while `/collect-roles` runs, Chrome may only navigate within jobright.ai.

The app starts each run with OUTREACH_COMMAND set to the command name (see runs/runner.py), so
this applies to collection runs only; research may visit LinkedIn and other sites. Anything that
is not a clean https URL on jobright.ai (or a subdomain) is refused. Exit 2 blocks the call and
the reason is shown to Claude. Chrome is the user's signed-in browser, so this is a hard fence.
"""

from __future__ import annotations

import json
import os
import re
import sys
from typing import Any
from urllib.parse import urlsplit

ALLOWED_HOST = "jobright.ai"
RESTRICTED = frozenset({"collect-roles"})
_HISTORY = frozenset({"reload", "back", "forward"})  # stay on the current, already-checked page
_HOST_RE = re.compile(r"^([a-z0-9-]+\.)*jobright\.ai$")
_BAD_URL_CHARS = re.compile(r"[\\\s\x00-\x1f\x7f]")  # Chrome reads "\" as "/"; no control chars
# page scripts that would navigate away or send data elsewhere (reading hrefs stays allowed)
_SCRIPT_ESCAPES = re.compile(
    r"location|window\s*\.\s*open|\bopen\s*\(|history\s*\.|\.href\s*=(?!=)|\.submit\s*\(|"
    r"\bfetch\s*\(|XMLHttpRequest|sendBeacon|WebSocket|eval\s*\(|Function\s*\(|import\s*\(",
    re.I,
)


def _reason(url: object) -> str:
    return f"Blocked: collecting roles may only open https://{ALLOWED_HOST} pages, not {url!r}."


def decide(event: dict[str, Any], command: str | None) -> tuple[bool, str]:
    if command not in RESTRICTED:
        return True, ""
    inp = event.get("tool_input") or {}
    if str(event.get("tool_name", "")).endswith("evaluate_script"):
        code = str(inp.get("function") or inp.get("script") or "")
        if _SCRIPT_ESCAPES.search(code):
            return False, "Blocked: page scripts may only read the Jobright page, not navigate."
        return True, ""
    url = inp.get("url")
    if isinstance(url, str) and _BAD_URL_CHARS.search(url.strip()):
        return False, _reason(url)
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
    on_site = bool(_HOST_RE.match(host))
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
