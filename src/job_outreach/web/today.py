"""Numbers and a to-do list for the Today screen. Read-only; every count links to its screen."""

from __future__ import annotations

from typing import Any

from job_outreach.models import (
    Company,
    CompanyStatus,
    Message,
    MessageStatus,
    Person,
    PersonStatus,
    Role,
    RoleStatus,
)
from job_outreach.outbox.service import OutboxService
from job_outreach.runs.store import RunStore
from job_outreach.store import Repo


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def today_summary(repo: Repo | None, box: OutboxService | None, store: RunStore) -> dict[str, Any]:
    daily = next((r for r in store.list_runs(50) if r.command == "daily"), None)
    out: dict[str, Any] = {
        "last_daily": None
        if daily is None
        else {
            "id": daily.id,
            "status": daily.status.value,
            "at": daily.ended_at or daily.started_at or daily.queued_at,
            "cost_usd": daily.cost_usd,
        },
        "todo": [],
    }
    if repo is None:
        return out
    roles = repo.list(Role)
    companies = repo.list(Company)
    people = repo.list(Person)
    msgs = repo.list(Message)
    out.update(
        roles_new=sum(r.status is RoleStatus.NEW for r in roles),
        roles_kept=sum(r.status is RoleStatus.KEPT for r in roles),
        companies=len(companies),
        patterns_confirmed=sum(c.status is CompanyStatus.CONFIRMED for c in companies),
        contacts_to_triage=sum(p.status is PersonStatus.FOUND for p in people),
        contacts_approved=sum(p.status is PersonStatus.APPROVED for p in people),
        drafts_waiting=sum(m.status is MessageStatus.DRAFT for m in msgs),
        approved_waiting=sum(m.status is MessageStatus.APPROVED for m in msgs),
    )
    if box is not None:
        snap = box.snapshot()
        out["linkedin_remaining"] = snap["linkedin_remaining"]
        out["window_open"] = snap["window_open"]
        out["no_senders"] = not snap["senders"]
    todo: list[dict[str, str]] = out["todo"]
    if out["roles_new"]:
        todo.append({"href": "/roles", "text": f"Review {_plural(out['roles_new'], 'new role')}"})
    if out["contacts_to_triage"]:
        n = _plural(out["contacts_to_triage"], "contact")
        todo.append({"href": "/contacts", "text": f"Triage {n} found by research"})
    if out["drafts_waiting"]:
        todo.append(
            {"href": "/outbox", "text": f"Approve {_plural(out['drafts_waiting'], 'draft')}"}
        )
    if out["approved_waiting"]:
        n = _plural(out["approved_waiting"], "approved message")
        todo.append({"href": "/outbox", "text": f"Send {n} from the Outbox"})
    if out.get("no_senders"):
        todo.append({"href": "/settings", "text": "Add a sender Gmail account in Settings"})
    if not roles and not todo:
        todo.append(
            {"href": "/runs", "text": "Nothing yet: run the daily pipeline to collect roles"}
        )
    return out
