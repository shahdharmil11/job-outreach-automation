"""PreToolUse hook: blocks a paid lookup (Hunter/Apollo/RocketReach) when over budget.

Reads the hook JSON on stdin; exit 2 + stderr message blocks the call. Fails closed.
"""

from __future__ import annotations

import json
import os
import re
import sys
from typing import Any
from urllib.parse import urlparse

from job_outreach.patterns.service import check_budget
from job_outreach.store import Repo

_DOMAIN = re.compile(r"^(?:[a-z0-9-]+\.)+[a-z]{2,}$")


def _as_domain(value: str) -> str | None:
    value = value.strip().lower()
    if "@" in value:
        value = value.rsplit("@", 1)[-1]
    elif "://" in value:
        value = urlparse(value).netloc
    value = value.removeprefix("www.")
    return value if _DOMAIN.match(value) else None


def extract_domain(tool_input: dict[str, Any]) -> str | None:
    """First field whose name mentions domain/email/url/website and holds a domain."""
    for key, value in tool_input.items():
        if isinstance(value, str) and re.search(r"domain|email|url|website", key, re.I):
            if (d := _as_domain(value)) is not None:
                return d
    return None


def decide(payload: dict[str, Any], repo: Repo) -> str | None:
    """Return a block reason, or None to allow."""
    decision = check_budget(repo, extract_domain(payload.get("tool_input") or {}), 1)
    return None if decision.allowed else decision.reason


def main(stdin_text: str, repo: Repo) -> int:
    try:
        reason = decide(json.loads(stdin_text), repo)
    except (ValueError, AttributeError) as e:
        print(f"budget hook: cannot read hook input ({e}); blocking", file=sys.stderr)
        return 2
    if reason:
        print(f"Blocked paid lookup: {reason}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    _repo = Repo.open(os.environ.get("OUTREACH_DB", "data/outreach.db"))
    sys.exit(main(sys.stdin.read(), _repo))
