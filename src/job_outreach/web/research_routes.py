"""Companies and Contacts screens (workstream E). Read/write only through Repo."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from typing import Any

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from job_outreach.models import (
    Channel,
    Company,
    ContactType,
    Message,
    Person,
    PersonStatus,
    Role,
    RoleStatus,
)
from job_outreach.research.record import MAX_PEOPLE_PER_COMPANY
from job_outreach.store import Repo

_TYPE_ORDER = {t: i for i, t in enumerate(ContactType)}
_OPEN = (RoleStatus.NEW, RoleStatus.KEPT)


def _best_roles(repo: Repo) -> dict[str, Role]:
    best: dict[str, Role] = {}
    for r in repo.list(Role):
        if r.status in _OPEN and (r.score or 0) > (
            best[r.company_domain].score or 0 if r.company_domain in best else -1
        ):
            best[r.company_domain] = r
    return best


def register(app: FastAPI, repo: Repo | None, page: Callable[..., Any]) -> None:
    @app.get("/companies", response_class=HTMLResponse)
    def companies(request: Request):
        people = Counter(p.company_domain for p in repo.list(Person)) if repo else Counter()
        best = _best_roles(repo) if repo else {}
        rows = (
            [(c, people[c.domain], best.get(c.domain)) for c in repo.list(Company)] if repo else []
        )
        rows.sort(key=lambda r: (-bool(r[1]), -((r[2].score or 0) if r[2] else 0), r[0].name))
        return page(request, "companies.html", "/companies", rows=rows, cap=MAX_PEOPLE_PER_COMPANY)

    @app.get("/companies/{domain}", response_class=HTMLResponse)
    def company_detail(request: Request, domain: str, notice: str = "", error: str = ""):
        company = repo.get(Company, domain.lower()) if repo else None
        if company is None and repo:  # collected roles, not researched yet
            known = repo.list(Role, company_domain=domain.lower())
            company = Company(domain=domain.lower(), name=known[0].company) if known else None
        if company is None:
            raise HTTPException(404, "no such company")
        people = sorted(
            repo.list(Person, company_domain=company.domain),
            key=lambda p: (p.rank or 999, _TYPE_ORDER[p.contact_type], p.full_name),
        )
        notes = {
            m.person_id: m
            for p in people
            for m in repo.list(Message, person_id=p.linkedin_id)
            if m.step == 0 and m.channel in (Channel.LINKEDIN_INVITE, Channel.LINKEDIN_DM)
        }
        roles = [r for r in repo.list(Role, company_domain=company.domain) if r.status in _OPEN]
        roles.sort(key=lambda r: r.score or 0, reverse=True)
        return page(
            request,
            "company_detail.html",
            "/companies",
            company=company,
            people=people,
            notes=notes,
            roles=roles,
            titles={r.key: r.title for r in repo.list(Role, company_domain=company.domain)},
            notice=notice,
            error=error,
        )

    @app.get("/contacts", response_class=HTMLResponse)
    def contacts(request: Request, status: str = "", type: str = "", company: str = ""):
        try:
            filters = {
                "status": PersonStatus(status) if status else None,
                "contact_type": ContactType(type) if type else None,
                "company_domain": company.lower() or None,
            }
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        people = sorted(
            repo.list(Person, **filters) if repo else [],
            key=lambda p: (p.company_domain, _TYPE_ORDER[p.contact_type], p.full_name),
        )
        return page(
            request,
            "contacts.html",
            "/contacts",
            people=people,
            f_status=status,
            f_type=type,
            f_company=company,
            statuses=list(PersonStatus),
            types=list(ContactType),
        )

    @app.post("/contacts/{linkedin_id}/status")
    def set_status(linkedin_id: str, status: str = Form(...)):
        if status not in {s.value for s in PersonStatus}:
            raise HTTPException(400, f"status must be one of {[s.value for s in PersonStatus]}")
        if repo is None or repo.get(Person, linkedin_id) is None:
            raise HTTPException(404, "no such person")
        repo.upsert(Person, {"linkedin_id": linkedin_id, "status": status})
        return RedirectResponse("/contacts", status_code=303)
