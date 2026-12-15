"""Write research findings through Repo: validate, cap per company, never downgrade triage."""

from __future__ import annotations

import json
from typing import Any

from job_outreach.models import (
    Channel,
    Company,
    ContactType,
    Message,
    Person,
    Role,
    RoleStatus,
    ValidationError,
    to_dict,
)
from job_outreach.outbox.compose import find_placeholders, validate_linkedin_invite
from job_outreach.research.people import normalize_finding
from job_outreach.store import Repo

MAX_PEOPLE_PER_COMPANY = 15
_PRIORITY = {
    ContactType.HIRING_MANAGER: 0,
    ContactType.RECRUITER: 1,
    ContactType.TEAM_MEMBER: 2,
    ContactType.ALUM: 3,
    ContactType.CONNECTION: 4,
}


def _save_note(repo: Repo, person_id: str, note: str) -> str | None:
    """Store the LinkedIn note as a draft. Returns why it was refused, or None."""
    note = note.strip()
    channel = Channel.LINKEDIN_INVITE
    if repo.get(Message, f"{person_id}:{channel.value}:0") is not None:
        return None  # never replace a note Dharmil may have edited, approved or sent
    if found := find_placeholders(note):
        return f"note: still has {found[0]}"
    try:
        validate_linkedin_invite(note)
        repo.upsert(
            Message,
            {"person_id": person_id, "channel": channel, "step": 0, "body": note,
             "template_id": "research"},
        )  # fmt: skip
    except ValidationError as exc:
        return f"note: {exc}"
    return None


def record_contacts(
    repo: Repo, company: dict[str, Any], findings: list[dict[str, Any]]
) -> dict[str, Any]:
    domain = str(company.get("domain") or "").strip().lower()
    with repo._tx():  # one transaction: cap check and writes cannot interleave
        existing_company = repo.get(Company, domain) if domain else None
        if existing_company is None and not str(company.get("name") or "").strip():
            raise ValueError("company name: required when the company is not stored yet")
        repo.upsert(
            Company,
            {k: company.get(k) for k in ("domain", "name", "linkedin_url", "brief")},
        )
        known = {p.linkedin_id for p in repo.list(Person, company_domain=domain)}
        slots = MAX_PEOPLE_PER_COMPANY - len(known)

        rejected: list[dict[str, Any]] = []
        candidates: list[dict[str, Any]] = []
        notes: dict[str, str] = {}
        for raw in findings:
            try:
                found = normalize_finding(raw, domain)
                if found.get("role_key") and repo.get(Role, found["role_key"]) is None:
                    raise ValueError(f"role_key: no such role {found['role_key']!r}")
                candidates.append(found)
                if str(raw.get("note") or "").strip():
                    notes[found["linkedin_id"]] = str(raw["note"])
            except (ValueError, AttributeError, TypeError) as exc:
                rejected.append(
                    {"linkedin_id": None, "name": str(raw.get("name")), "reason": str(exc)}
                )

        merged: dict[str, dict[str, Any]] = {}
        for c in candidates:  # same profile found by several searches: merge, one slot
            prev = merged.get(c["linkedin_id"], {})
            best = min(
                (prev.get("contact_type"), c["contact_type"]),
                key=lambda t: _PRIORITY[ContactType(t)] if t else 99,
            )
            merged[c["linkedin_id"]] = {
                **prev,
                **{k: v for k, v in c.items() if v is not None},
                "contact_type": best,
            }
        candidates = list(merged.values())
        for c in list(candidates):
            other = repo.get(Person, c["linkedin_id"])
            if other is not None and other.company_domain != domain:
                candidates.remove(c)
                rejected.append(
                    {
                        "linkedin_id": c["linkedin_id"],
                        "reason": f"already stored under {other.company_domain}; not moved",
                    }
                )
        updates = [c for c in candidates if c["linkedin_id"] in known]
        fresh = sorted(
            (c for c in candidates if c["linkedin_id"] not in known),
            key=lambda c: (c.get("rank") or 999, _PRIORITY[ContactType(c["contact_type"])]),
        )
        take, over = fresh[: max(slots, 0)], fresh[max(slots, 0) :]
        for c in over:
            rejected.append(
                {
                    "linkedin_id": c["linkedin_id"],
                    "reason": f"company cap of {MAX_PEOPLE_PER_COMPANY} people reached",
                }
            )
        accepted = []
        for c in updates + take:
            try:
                accepted.append(to_dict(repo.upsert(Person, c)))
            except ValidationError as exc:
                rejected.append({"linkedin_id": c["linkedin_id"], "reason": str(exc)})
                continue
            if c["linkedin_id"] in notes:
                if why := _save_note(repo, c["linkedin_id"], notes[c["linkedin_id"]]):
                    rejected.append({"linkedin_id": c["linkedin_id"], "reason": why})
    order = {c["linkedin_id"]: i for i, c in enumerate(candidates)}
    accepted.sort(key=lambda a: order[a["linkedin_id"]])
    rejected.sort(key=lambda r: order.get(r["linkedin_id"], -1))
    return {"accepted": accepted, "rejected": rejected}


def _open_roles(repo: Repo, domain: str, limit: int = 3) -> list[dict[str, Any]]:
    roles = [
        r
        for r in repo.list(Role, company_domain=domain)
        if r.status in (RoleStatus.NEW, RoleStatus.KEPT)
    ]
    roles.sort(key=lambda r: (r.status is RoleStatus.KEPT, r.score or 0), reverse=True)
    out = []
    for r in roles[:limit]:
        row = {
            k: getattr(r, k)
            for k in ("key", "title", "location", "posted_at", "match", "h1b", "salary",
                      "summary", "apply_url")
        }  # fmt: skip
        row["details"] = json.loads(r.details) if r.details else {}
        out.append(row)
    return out


def research_context(repo: Repo, domain: str, profile: str = "") -> dict[str, Any]:
    domain = domain.strip().lower()
    company = repo.get(Company, domain)
    people = repo.list(Person, company_domain=domain)
    return {
        "domain": domain,
        "company": to_dict(company) if company else None,
        "open_roles": _open_roles(repo, domain),
        "my_profile": profile,
        "people_found": len(people),
        "slots_left": max(MAX_PEOPLE_PER_COMPANY - len(people), 0),
        "known_people": [
            {"linkedin_id": p.linkedin_id, "name": p.full_name, "type": p.contact_type.value}
            for p in people
        ],
    }
