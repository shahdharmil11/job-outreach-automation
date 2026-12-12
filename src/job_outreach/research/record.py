"""Write research findings through Repo: validate, cap per company, never downgrade triage."""

from __future__ import annotations

from typing import Any

from job_outreach.models import Company, ContactType, Person, ValidationError, to_dict
from job_outreach.research.people import normalize_finding
from job_outreach.store import Repo

MAX_PEOPLE_PER_COMPANY = 10
_PRIORITY = {
    ContactType.HIRING_MANAGER: 0,
    ContactType.RECRUITER: 1,
    ContactType.TEAM_MEMBER: 2,
    ContactType.ALUM: 3,
    ContactType.CONNECTION: 4,
}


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
            {k: company.get(k) for k in ("domain", "name", "linkedin_url")},
        )
        known = {p.linkedin_id for p in repo.list(Person, company_domain=domain)}
        slots = MAX_PEOPLE_PER_COMPANY - len(known)

        rejected: list[dict[str, Any]] = []
        candidates: list[dict[str, Any]] = []
        for raw in findings:
            try:
                candidates.append(normalize_finding(raw, domain))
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
            key=lambda c: _PRIORITY[ContactType(c["contact_type"])],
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
    order = {c["linkedin_id"]: i for i, c in enumerate(candidates)}
    accepted.sort(key=lambda a: order[a["linkedin_id"]])
    rejected.sort(key=lambda r: order.get(r["linkedin_id"], -1))
    return {"accepted": accepted, "rejected": rejected}


def research_context(repo: Repo, domain: str) -> dict[str, Any]:
    domain = domain.strip().lower()
    company = repo.get(Company, domain)
    people = repo.list(Person, company_domain=domain)
    return {
        "domain": domain,
        "company": to_dict(company) if company else None,
        "people_found": len(people),
        "slots_left": max(MAX_PEOPLE_PER_COMPANY - len(people), 0),
        "known_people": [
            {"linkedin_id": p.linkedin_id, "name": p.full_name, "type": p.contact_type.value}
            for p in people
        ],
    }
