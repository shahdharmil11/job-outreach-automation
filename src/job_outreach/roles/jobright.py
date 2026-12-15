"""Read roles from the Jobright page Dharmil is signed in to. Plain Python, no Claude usage.

Opens his Recommended and Liked lists in the app's Chrome once per run, scrolls a little, and
keeps the job list the page itself loads. It never clicks, applies, likes or hides anything, and
never calls Jobright's endpoints on its own. His filters on Jobright decide what is in the list.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any

from job_outreach.browser.cdp import PageError, Tab

RECOMMENDED = "https://jobright.ai/jobs/recommend"
LIKED = "https://jobright.ai/jobs/liked"
_MAX_PEOPLE = 5


class JobrightSignedOut(RuntimeError):
    """The app's Chrome has no Jobright session."""


def _people(items: Any, relation: str) -> list[dict[str, Any]]:
    out = []
    for p in (items or [])[:_MAX_PEOPLE]:
        url = p.get("linkedinUrl") or p.get("plinkedinUrl")
        name = p.get("fullName") or p.get("pname")
        if url and name:
            out.append(
                {
                    "name": name,
                    "title": p.get("jobTitle") or p.get("ptitle") or "",
                    "url": url,
                    "relation": relation
                    + (f" ({p['matchSchoolName']})" if p.get("matchSchoolName") else ""),
                }
            )
    return out


def to_raw(item: dict[str, Any], *, liked: bool = False) -> dict[str, Any]:
    """One entry of Jobright's job list -> the raw fields `ingest_roles` takes."""
    job, co = item.get("jobResult") or {}, item.get("companyResult") or {}
    personal = job.get("personalSocialConnections") or {}
    details = {
        "responsibilities": (job.get("coreResponsibilities") or [])[:6],
        "must_have": ((job.get("qualifications") or {}).get("mustHave") or [])[:6],
        "skills": [s["skill"] for s in (job.get("jdCoreSkills") or []) if s.get("skill")][:12],
        "company": co.get("gptShortDescription") or co.get("companyDesc") or "",
        "funding": co.get("fundraisingCurrentStage") or "",
        "company_linkedin": co.get("companyLinkedinURL") or "",
        "people": [
            *_people(personal.get("school"), "alum"),
            *_people(personal.get("company"), "former colleague"),
            *_people(job.get("socialConnections"), "on the team"),
            *_people(co.get("leadership"), "leadership"),
        ],
    }
    score = item.get("displayScore")
    raw = {
        "job_id": job.get("jobId"),
        "job_url": f"https://jobright.ai/jobs/info/{job.get('jobId')}",
        "title": job.get("jobTitle"),
        "company": co.get("companyName"),
        "company_url": co.get("companyURL"),
        "location": job.get("jobLocation"),
        "remote": job.get("isRemote"),
        "posted": job.get("publishTimeDesc"),
        "apply_url": job.get("applyLink") or job.get("originalUrl"),
        "match": round(float(score), 1) if score is not None else None,
        "h1b": job.get("isH1bSponsor"),
        "salary": job.get("salaryDesc"),
        "summary": job.get("jobSummary"),
        "details": json.dumps(details, ensure_ascii=False),
    }
    if liked:
        raw["liked"] = True
    return raw


def jobs_in(body: str) -> list[dict[str, Any]]:
    """Job entries in one response body; [] for anything that is not a job list."""
    try:
        data = json.loads(body)
    except ValueError:
        return []
    result = data.get("result") if isinstance(data, dict) else None
    items = result.get("jobList") if isinstance(result, dict) else result
    if not isinstance(items, list):
        return []
    return [i for i in items if isinstance(i, dict) and (i.get("jobResult") or {}).get("jobId")]


def read_list(tab: Tab, url: str, scrolls: int, settle: float = 2.5) -> list[dict[str, Any]]:
    bodies = tab.capture(url, match="/swan/", scrolls=scrolls, settle=settle)
    if not tab.eval("location.hostname.endsWith('jobright.ai') && location.pathname !== '/'"):
        raise JobrightSignedOut(
            "Jobright is signed out in the app's Chrome window; sign in there and run again"
        )
    seen: dict[str, dict[str, Any]] = {}
    for body in bodies:
        for item in jobs_in(body):
            seen.setdefault(item["jobResult"]["jobId"], item)
    return list(seen.values())


def collect(
    say: Callable[[str], None] = lambda _t: None,
    *,
    open_tab: Callable[[], Tab] = Tab,
    scrolls: int = 8,
) -> list[dict[str, Any]]:
    """Raw roles from the Recommended and Liked lists; a liked role is returned once, as liked."""
    raws: dict[str, dict[str, Any]] = {}
    with open_tab() as tab:
        recommended = read_list(tab, RECOMMENDED, scrolls)
        say(f"Jobright: {len(recommended)} recommended roles")
        for item in recommended:
            raws[item["jobResult"]["jobId"]] = to_raw(item)
        time.sleep(1)
        try:
            liked = read_list(tab, LIKED, 1)
        except PageError as exc:
            say(f"Liked list not read: {exc}")
            liked = []
        say(f"Jobright: {len(liked)} liked roles")
        for item in liked:
            raws[item["jobResult"]["jobId"]] = to_raw(item, liked=True)
    return list(raws.values())
