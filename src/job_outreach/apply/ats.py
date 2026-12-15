"""Detect which application system (ATS) serves an apply URL."""

from __future__ import annotations

import re
from urllib.parse import urlparse

_HOST_RULES: tuple[tuple[str, str], ...] = (
    (r"(^|\.)greenhouse\.io$", "greenhouse"),
    (r"(^|\.)lever\.co$", "lever"),
    (r"(^|\.)ashbyhq\.com$", "ashby"),
    (r"(^|\.)myworkdayjobs\.com$|(^|\.)myworkdaysite\.com$", "workday"),
    (r"(^|\.)icims\.com$", "icims"),
    (r"(^|\.)taleo\.net$", "taleo"),
    (r"(^|\.)oraclecloud\.com$|(^|\.)oracle\.com$", "oracle"),
    (r"(^|\.)successfactors\.(com|eu)$", "successfactors"),
    (r"(^|\.)jobs\.apple\.com$", "apple"),
    (r"(^|\.)google\.com$", "google"),
    (r"(^|\.)metacareers\.com$", "meta"),
    (r"(^|\.)microsoft\.com$", "microsoft"),
    (r"(^|\.)tesla\.com$", "tesla"),
    (r"(^|\.)amazon\.jobs$", "amazon"),
    (r"(^|\.)smartrecruiters\.com$", "smartrecruiters"),
    (r"(^|\.)eightfold\.ai$", "eightfold"),
    (r"(^|\.)linkedin\.com$", "linkedin"),
)

# Systems that make you sign in or create an account before applying.
_ACCOUNT_REQUIRED = frozenset(
    {
        "workday", "icims", "taleo", "oracle", "successfactors", "apple", "google", "meta",
        "microsoft", "tesla", "amazon", "eightfold", "linkedin",
    }
)  # fmt: skip


def detect_ats(url: str) -> str:
    parsed = urlparse(url or "")
    host = (parsed.hostname or "").lower()
    for pattern, name in _HOST_RULES:
        if re.search(pattern, host):
            return name
    if re.search(r"[?&]gh_jid=", parsed.query and "?" + parsed.query or ""):
        return "greenhouse"
    return "other"


def needs_account(ats: str) -> bool:
    return ats in _ACCOUNT_REQUIRED
