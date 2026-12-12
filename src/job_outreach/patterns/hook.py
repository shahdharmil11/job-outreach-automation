"""PreToolUse hook: blocks a paid lookup (Hunter/Apollo/RocketReach) when over budget.

Reads the hook JSON on stdin; exit 2 + stderr message blocks the call. Fails closed.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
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


FREE_MAIL = frozenset({"gmail.com", "yahoo.com", "outlook.com", "hotmail.com", "icloud.com"})
_NOT_COMPANY = frozenset({"linkedin.com"})


def extract_domain(tool_input: dict[str, Any]) -> str | None:
    """Company domain: `*domain*` fields first, then email/website/url; never LinkedIn/free mail."""
    for pattern in (r"domain", r"website|url|email"):
        for key, value in tool_input.items():
            if isinstance(value, str) and re.search(pattern, key, re.I):
                d = _as_domain(value)
                if d and d not in FREE_MAIL and d not in _NOT_COMPANY:
                    return d
    return None


def _records(tool_input: dict[str, Any]) -> int:
    """Credits to charge: longest list in the input (bulk tools), at least 1."""
    return max([1, *(len(v) for v in tool_input.values() if isinstance(v, list))])


def decide(payload: dict[str, Any], repo: Repo) -> str | None:
    """Return a block reason, or None to allow."""
    tool_input = payload.get("tool_input") or {}
    if not isinstance(tool_input, dict):
        raise ValueError("tool_input must be an object")
    domain = extract_domain(tool_input)
    credits = _records(tool_input)
    if domain is None and credits > 1:
        return "bulk lookup without a single company domain is not allowed; look up one company"
    decision = check_budget(repo, domain, credits)
    return None if decision.allowed else decision.reason


def main(stdin_text: str, repo: Repo) -> int:
    try:
        reason = decide(json.loads(stdin_text), repo)
    except Exception as e:  # fail closed on anything unexpected
        print(f"budget hook: cannot read hook input ({e}); blocking", file=sys.stderr)
        return 2
    if reason:
        print(f"Blocked paid lookup: {reason}", file=sys.stderr)
        return 2
    return 0


def _cli() -> int:
    try:
        root = Path(os.environ.get("CLAUDE_PROJECT_DIR", "."))
        db = root / os.environ.get("OUTREACH_DB", "data/outreach.db")
        if not db.exists():
            # no ledger yet means nothing was ever spent; start one at the project root
            db.parent.mkdir(parents=True, exist_ok=True)
        return main(sys.stdin.read(), Repo.open(db))
    except Exception as e:
        print(f"budget hook failed ({e}); blocking", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(_cli())
