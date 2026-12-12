"""PreToolUse hook: the browser agent must never open the local app or local files.

Approving and sending happen in the app at localhost, and a browser click there looks like the
user's own. So `/send` (Claude in Chrome) may not navigate to loopback addresses or file: URLs.
Exit 2 blocks the call and the reason is shown to Claude.
"""

from __future__ import annotations

import ipaddress
import json
import sys
from typing import Any
from urllib.parse import urlsplit

_REASON = (
    "Blocked: the browser agent may not open the local app or local files. "
    "Approvals and sends are made by the user in the app, never by the agent."
)


def _loopback(host: str) -> bool:
    host = host.rstrip(".").lower()
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        return addr.is_loopback or addr.is_unspecified
    # Not a normal IP literal but all digits/hex/dots (2130706433, 0x7f000001, 127.1): refuse.
    return host.startswith("0x") or host.replace(".", "").isdigit()


def decide(event: dict[str, Any]) -> tuple[bool, str]:
    url = (event.get("tool_input") or {}).get("url")
    if not url:
        return True, ""
    url = str(url).strip()
    if url.lower() in ("back", "forward"):
        return True, ""
    if "://" not in url and not url.lower().startswith(("file:", "about:", "data:", "javascript:")):
        url = "//" + url  # bare "localhost:8000/x" must not hide its host
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
    except ValueError:
        return False, _REASON
    if parts.scheme.lower() in ("file", "javascript", "data", "chrome", "view-source"):
        return False, _REASON
    if host and _loopback(host):
        return False, _REASON
    return True, ""


def main() -> None:
    ok, reason = decide(json.load(sys.stdin))
    if not ok:
        print(reason, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
