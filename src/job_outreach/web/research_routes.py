"""Companies and Contacts screens (workstream E). Read/write only through Repo."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from typing import Any

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from job_outreach.models import Company, ContactType, Person, PersonStatus
from job_outreach.research.record import MAX_PEOPLE_PER_COMPANY
from job_outreach.store import Repo

_TYPE_ORDER = {t: i for i, t in enumerate(ContactType)}


def register(app: FastAPI, repo: Repo | None, page: Callable[..., Any]) -> None:
    @app.get("/companies", response_class=HTMLResponse)
    def companies(request: Request):
        people = Counter(p.company_domain for p in repo.list(Person)) if repo else Counter()
        rows = [(c, people[c.domain]) for c in repo.list(Company)] if repo else []
        return page(request, "companies.html", "/companies", rows=rows, cap=MAX_PEOPLE_PER_COMPANY)

    @app.get("/companies/{domain}", response_class=HTMLResponse)
    def company_detail(request: Request, domain: str):
        company = repo.get(Company, domain.lower()) if repo else None
        if company is None:
            raise HTTPException(404, "no such company")
        people = sorted(
            repo.list(Person, company_domain=company.domain),
            key=lambda p: (_TYPE_ORDER[p.contact_type], p.full_name),
        )
        return page(request, "company_detail.html", "/companies", company=company, people=people)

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
