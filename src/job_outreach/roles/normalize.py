"""Turn what the agent read off a Jobright page into fields for a `Role`. Pure, no I/O."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlparse

from job_outreach.models import ValidationError

SOURCE = "jobright"

# Hosts that are job boards or social sites, never a company's own domain.
AGGREGATOR_DOMAINS = frozenset(
    {"jobright.ai", "linkedin.com", "indeed.com", "glassdoor.com", "google.com", "facebook.com"}
)

_ATS_HOSTS = {
    "greenhouse.io": "greenhouse",
    "lever.co": "lever",
    "ashbyhq.com": "ashby",
    "myworkdayjobs.com": "workday",
    "smartrecruiters.com": "smartrecruiters",
    "icims.com": "icims",
    "jobvite.com": "jobvite",
    "workable.com": "workable",
    "bamboohr.com": "bamboohr",
}

_RELATIVE = re.compile(r"^(\d+)\s*(minute|min|hour|hr|day|week)s?\s+ago$", re.I)
_UNIT = {"minute": "minutes", "min": "minutes", "hour": "hours", "hr": "hours", "day": "days"}


def _clean(raw: dict[str, Any], name: str) -> str | None:
    value = raw.get(name)
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _host(value: str) -> str:
    value = value.strip().lower()
    host = urlparse(value if "://" in value else f"//{value}").netloc or value
    host = host.split("@")[-1].split(":")[0]
    return host.removeprefix("www.")


def _is_or_under(host: str, domain: str) -> bool:
    return host == domain or host.endswith("." + domain)


def company_domain(raw: dict[str, Any]) -> str:
    for field in ("company_domain", "company_url"):
        value = _clean(raw, field)
        if value:
            host = _host(value)
            if any(_is_or_under(host, d) for d in AGGREGATOR_DOMAINS):
                continue
            return host
    raise ValidationError(
        "company domain: not found; give company_domain or the company's own website URL "
        "(not jobright/linkedin)"
    )


def job_id(raw: dict[str, Any]) -> str:
    explicit = _clean(raw, "job_id")
    if explicit:
        return explicit
    path = urlparse(_clean(raw, "job_url") or "").path.rstrip("/")
    match = re.search(r"/jobs?/(?:info/)?([A-Za-z0-9_-]{6,})$", path)
    if match:
        return match.group(1)
    raise ValidationError("job id: not found; give job_id or a job_url ending in the id")


def parse_posted(text: str | None, now: datetime) -> str | None:
    if not text or not text.strip():
        return None
    text = text.strip()
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        parsed = None
    if parsed is not None:
        if parsed.tzinfo is None:  # naive or date-only: treat as UTC so comparisons never crash
            parsed = parsed.replace(tzinfo=now.tzinfo or UTC)
        return parsed.isoformat()
    low = text.lower()
    if low in ("just now", "now", "today"):
        return now.isoformat()
    if low == "yesterday":
        return (now - timedelta(days=1)).isoformat()
    m = _RELATIVE.match(low)
    if not m:
        return None
    n, unit = int(m.group(1)), m.group(2)
    delta = timedelta(weeks=n) if unit == "week" else timedelta(**{_UNIT[unit]: n})
    return (now - delta).isoformat()


def infer_level(title: str) -> str | None:
    t = title.lower()
    rules = [
        ("intern", r"\bintern(ship)?\b"),
        ("staff", r"\b(staff|principal|distinguished)\b"),
        ("senior", r"\b(senior|sr\.?|lead)\b"),
        ("entry", r"\b(new grad|junior|jr\.?|entry[- ]level|associate|graduate|early career)\b"),
        ("mid", r"\b(ii|2)\b"),
    ]
    for level, pattern in rules:
        if re.search(pattern, t):
            return level
    return None


def detect_ats(apply_url: str | None) -> str | None:
    if not apply_url:
        return None
    host = _host(apply_url)
    for suffix, name in _ATS_HOSTS.items():
        if _is_or_under(host, suffix):
            return name
    return None


def normalize_raw(raw: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    """Raw page fields -> `Repo.upsert(Role, ...)` data; ValidationError says what is wrong."""
    now = now or datetime.now(UTC)
    out: dict[str, Any] = {"source": SOURCE}
    for name in ("title", "company", "job_url"):
        value = _clean(raw, name)
        if value is None:
            raise ValidationError(f"{name}: must not be empty")
        out[name] = value
    out["source_job_id"] = job_id(raw)
    out["company_domain"] = company_domain(raw)
    location = _clean(raw, "location")
    if location:
        out["location"] = location
        if re.search(r"\bremote\b", location, re.I):
            out["remote"] = True
    if isinstance(raw.get("remote"), bool) and raw["remote"]:
        out["remote"] = True
    posted = parse_posted(_clean(raw, "posted"), now)
    if posted:
        out["posted_at"] = posted
    level = _clean(raw, "level") or infer_level(out["title"])
    if level:
        out["level"] = level
    apply_url = _clean(raw, "apply_url")
    if apply_url:
        out["apply_url"] = apply_url
        ats = detect_ats(apply_url)
        if ats:
            out["ats"] = ats
    for name in ("salary", "summary", "details"):
        value = _clean(raw, name)
        if value:
            out[name] = value
    if isinstance(raw.get("h1b"), bool):
        out["h1b"] = raw["h1b"]
    if isinstance(raw.get("match"), int | float) and not isinstance(raw["match"], bool):
        out["match"] = min(100.0, max(0.0, float(raw["match"])))
    if raw.get("liked") is True:  # never send False: a merge would un-like a liked role
        out["liked"] = True
    return out
