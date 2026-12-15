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
# the providers' own words when a call cost nothing
_NOT_CHARGED = r"no credits were charged|needs a paid apollo plan|rate limit reached"
UNKNOWN_DOMAIN = "unknown.invalid"  # ledger needs a domain; counts toward the daily cap only


def extract_domain(tool_input: dict[str, Any]) -> str | None:
    """Company domain: `*domain*` fields first, then email/website/url; never LinkedIn/free mail."""
    meta = tool_input.get("metadata")  # RocketReach's free-form field, for lookups by profile URL
    fields = {**(meta if isinstance(meta, dict) else {}), **tool_input}
    for pattern in (r"domain", r"website|url|email"):
        for key, value in fields.items():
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


_PROVIDERS = (("hunter", "hunter"), ("apollo", "apollo"), ("rocketreach", "rocketreach"))


def _provider(tool_name: str) -> str | None:
    lowered = tool_name.lower()
    return next((p for needle, p in _PROVIDERS if needle in lowered), None)


def record_spend(payload: dict[str, Any], repo: Repo) -> bool:
    """PostToolUse: append the paid lookup to the ledger. Returns False if nothing was logged
    (not a lookup provider, or the call errored so no credit was spent)."""
    tool_name = str(payload.get("tool_name", ""))
    provider = _provider(tool_name)
    if provider is None:
        return False
    response = payload.get("tool_response")
    if isinstance(response, dict) and response.get("is_error"):
        return False
    if re.search(_NOT_CHARGED, json.dumps(response, default=str), re.I):
        return False
    tool_input = payload.get("tool_input") or {}
    if not isinstance(tool_input, dict):
        tool_input = {}
    repo.append_lookup(
        {
            "provider": provider,
            "domain": extract_domain(tool_input) or UNKNOWN_DOMAIN,
            "query": tool_name,
            "credits": _records(tool_input),
            "result_summary": "auto-logged by PostToolUse hook",
        }
    )
    return True


def main_post(stdin_text: str, repo: Repo) -> int:
    """Never blocks (the call already happened); reports failures on stderr, exit 1."""
    try:
        record_spend(json.loads(stdin_text), repo)
    except Exception as e:
        print(f"spend hook: could not log lookup ({e}); log it with log_lookup", file=sys.stderr)
        return 1
    return 0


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
        run = main_post if "--post" in sys.argv[1:] else main
        return run(sys.stdin.read(), Repo.open(db))
    except Exception as e:
        print(f"budget hook failed ({e}); blocking", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(_cli())
