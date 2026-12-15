"""Decide, per role, whether to apply or why not. Pure and deterministic."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from job_outreach.apply.ats import detect_ats, needs_account
from job_outreach.roles.scoring import Prefs

_TRACKING = ("utm_", "jr_id", "ref", "source", "gh_src", "lever-source")


@dataclass(frozen=True)
class Role:
    company: str
    title: str
    url: str
    location: str = ""
    jobright_id: str = ""


@dataclass(frozen=True)
class Planned:
    role: Role
    action: str  # apply | skip | needs_login | needs_you
    ats: str
    reason: str = ""


def clean_url(url: str) -> str:
    p = urlparse(url.strip())
    gh = dict(parse_qsl(p.query)).get("gh_jid")
    if gh and "greenhouse.io" not in (p.hostname or ""):
        # Company-site Greenhouse embeds: the hosted form resolves the board from the token.
        return f"https://boards.greenhouse.io/embed/job_app?token={gh}"
    q = [(k, v) for k, v in parse_qsl(p.query) if not k.lower().startswith(_TRACKING)]
    return urlunparse(p._replace(query=urlencode(q), fragment=""))


def _amazon_family(company: str, prefs: Prefs) -> bool:
    c = company.lower()
    return c in prefs.excluded_companies or any(
        w in c for w in ("amazon", "aws", "twitch", "audible", "zappos", "whole foods")
    )


def plan_roles(
    roles: Iterable[Role], already: set[str], prefs: Prefs | None = None
) -> list[Planned]:
    prefs = prefs or Prefs()
    done = {clean_url(u) for u in already if u}
    seen: set[str] = set()
    out: list[Planned] = []
    for r in roles:
        url = clean_url(r.url) if r.url else ""
        r = replace(r, url=url)
        ats = detect_ats(url)
        if _amazon_family(r.company, prefs):
            out.append(Planned(r, "skip", ats, "Amazon-family cooldown"))
        elif not url:
            out.append(Planned(r, "needs_you", ats, "no apply link found"))
        elif url in done:
            out.append(Planned(r, "skip", ats, "already in Applications"))
        elif url in seen:
            out.append(Planned(r, "skip", ats, "duplicate listing"))
        elif needs_account(ats):
            out.append(Planned(r, "needs_login", ats, f"{ats} needs an account"))
        else:
            out.append(Planned(r, "apply", ats))
        if url:
            seen.add(url)
    return out
