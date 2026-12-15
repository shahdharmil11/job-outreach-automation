"""Pure helpers that turn what the agent read on a LinkedIn page into validated Person data."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import unquote, urlsplit

from job_outreach.models import ContactType

_SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "phd", "md", "mba", "cpa", "pmp"}
_RECRUITER_RE = re.compile(r"\b(recruit\w*|talent|sourcer|sourcing|staffing|headhunter)\b", re.I)
_MANAGER_RE = re.compile(
    r"\b(engineering manager|manager,? engineering|(senior |sr\.? )?manager|director|"
    r"head of|vp|vice president|cto|chief|lead|principal engineer|team lead|tech lead)\b",
    re.I,
)
_ENGINEER_MANAGER_RE = re.compile(
    r"\b(engineering|software|platform|data|ml|ai|infrastructure)\b", re.I
)


def linkedin_id_from_url(url: str) -> str:
    """`https://www.linkedin.com/in/Jane-Doe-1/?x=y` -> `jane-doe-1`."""
    raw = (url or "").strip()
    if raw and "://" not in raw:
        raw = "https://" + raw
    parts = urlsplit(raw)
    host = (parts.hostname or "").lower()
    if host != "linkedin.com" and not host.endswith(".linkedin.com"):
        raise ValueError(f"not a linkedin.com profile url: {url!r}")
    segs = [s for s in parts.path.split("/") if s]
    if len(segs) < 2 or segs[0] != "in":
        raise ValueError(f"not a linkedin.com/in/<id> profile url: {url!r}")
    ident = unquote(segs[1]).lower()
    if "/" in ident or "\\" in ident or not ident.strip():
        raise ValueError(f"bad linkedin profile id in {url!r}")
    return ident


def split_name(full_name: str) -> tuple[str, str]:
    """First token is the first name; the last name is the rest minus credentials and suffixes."""
    base = full_name.split(",")[0]
    tokens = [t for t in base.split() if t.strip(".").lower() not in _SUFFIXES]
    if len(tokens) < 2:
        raise ValueError(f"need a first and last name, got {full_name!r}")
    middle_initial = len(tokens) > 2 and len(tokens[1].strip(".")) == 1
    last = tokens[2:] if middle_initial else tokens[1:]
    return tokens[0], " ".join(last)


def classify_title(title: str) -> ContactType:
    """Deterministic title -> ContactType. Recruiter wins over manager ("Recruiting Manager")."""
    if _RECRUITER_RE.search(title):
        return ContactType.RECRUITER
    if _MANAGER_RE.search(title) and (
        _ENGINEER_MANAGER_RE.search(title)
        or re.search(r"\b(director|head of|vp|chief|cto)\b", title, re.I)
    ):
        return ContactType.HIRING_MANAGER
    return ContactType.TEAM_MEMBER


def _degree(value: Any) -> int | None:
    if value is None or value == "":
        return None
    m = re.match(r"\s*([123])", str(value))
    if not m:
        raise ValueError(f"degree: expected 1st/2nd/3rd, got {value!r}")
    return int(m.group(1))


def normalize_finding(raw: dict[str, Any], company_domain: str) -> dict[str, Any]:
    """Validate one scraped person and shape it as an `upsert_person` payload."""
    for field in ("name", "title", "url"):
        if not isinstance(raw.get(field), str) or not raw[field].strip():
            raise ValueError(f"{field}: required, must be text")
    linkedin_id = linkedin_id_from_url(raw["url"])
    first, last = split_name(raw["name"])
    degree = _degree(raw.get("degree"))
    explicit = raw.get("type")
    if explicit:
        ctype = ContactType(explicit)
    else:
        ctype = classify_title(raw["title"])
        if ctype is ContactType.TEAM_MEMBER and degree == 1:
            ctype = ContactType.CONNECTION
    out: dict[str, Any] = {
        "linkedin_id": linkedin_id,
        "full_name": " ".join(raw["name"].split()),
        "first": first,
        "last": last,
        "company_domain": company_domain.strip().lower(),
        "title": " ".join(raw["title"].split()),
        "contact_type": ctype.value,
        "linkedin_url": f"https://www.linkedin.com/in/{linkedin_id}",
        "degree": degree,
    }
    if raw.get("why"):
        out["why"] = str(raw["why"]).strip()
    if raw.get("rank") is not None:
        out["rank"] = raw["rank"]
    if raw.get("role_key"):
        out["role_key"] = str(raw["role_key"])
    return out
