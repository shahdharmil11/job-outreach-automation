"""`outreach-db` MCP server: the only way Claude reads or writes the outreach data.

Run: `uv run python -m job_outreach.mcp_server` (stdio). DB path from $OUTREACH_DB,
default `data/outreach.db`. Every write is validated by the same rules the app uses.
"""

from __future__ import annotations

import functools
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from job_outreach.browser.launch import ensure_chrome
from job_outreach.daily.plan import DEFAULT_LIMIT
from job_outreach.daily.plan import plan_daily as _plan_daily
from job_outreach.models import (
    Company,
    EmailAddress,
    Entity,
    Message,
    MessageStatus,
    Person,
    Role,
    ValidationError,
    field_names,
    required_fields,
    to_dict,
)
from job_outreach.roles.ingest import ingest_roles as _ingest_roles
from job_outreach.roles.jobright import collect
from job_outreach.store import IllegalTransition, Repo

INSTRUCTIONS = (
    "Validated store for the job-outreach pipeline. Upserts are idempotent by natural key and "
    "merge: omitted or empty fields never overwrite stored values. Message status changes only "
    "through transition_message. Errors say exactly what to fix."
)


def guarded(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Surface rule violations to Claude verbatim instead of a generic crash message."""

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            return fn(*args, **kwargs)
        except (ValidationError, IllegalTransition) as exc:
            raise ToolError(str(exc)) from exc

    return wrapper


def _fields_doc(cls: type[Entity]) -> str:
    req = set(required_fields(cls))
    return (
        "Fields: "
        + ", ".join(f"{n}{'*' if n in req else ''}" for n in field_names(cls))
        + " (* required)"
    )


def build_server(repo: Repo) -> MCPServer:
    mcp = MCPServer("outreach-db", instructions=INSTRUCTIONS)

    def upsert_tool(name: str, cls: type[Entity], key_doc: str) -> None:
        def tool(data: dict[str, Any]) -> dict[str, Any]:
            return to_dict(repo.upsert(cls, data))

        tool.__name__ = name
        mcp.tool(
            name=name,
            description=f"Create or update a {cls.__name__} keyed by {key_doc}. {_fields_doc(cls)}",
        )(guarded(tool))

    upsert_tool("upsert_role", Role, "source + source_job_id")
    upsert_tool("upsert_company", Company, "domain")
    upsert_tool("upsert_person", Person, "linkedin_id (company must exist)")
    upsert_tool("upsert_email", EmailAddress, "person_id (person must exist)")
    upsert_tool("upsert_message", Message, "person_id + channel + step (lifecycle fields excluded)")

    @mcp.tool()
    @guarded
    def ingest_roles(items: list[dict[str, Any]]) -> dict[str, Any]:
        """Save roles read off Jobright pages. Pass raw page fields; the server cleans and scores.

        Each item: job_url*, title*, company*, company_url or company_domain* (the COMPANY's own
        site, never jobright/linkedin), job_id (else taken from job_url), location, posted
        (as shown, e.g. '3 hours ago', or ISO), apply_url, liked (true only for the Liked tab).
        Roles older than 24h are skipped unless liked. Bad items are reported in `errors`, the
        rest are saved. Existing status (kept/skipped) and liked are never reset.
        """
        return _ingest_roles(repo, items).to_dict()

    @mcp.tool()
    @guarded
    def collect_roles() -> dict[str, Any]:
        """Read Jobright's Recommended and Liked lists in the app's Chrome and save the roles.
        Takes about a minute and needs no page driving from you."""
        try:
            ensure_chrome(Path("data/chrome-profile"))
            raws = collect()
        except RuntimeError as exc:
            raise ToolError(str(exc)) from exc
        return {"read": len(raws), **_ingest_roles(repo, raws).to_dict()}

    @mcp.tool()
    @guarded
    def list_roles(status: str | None = None) -> list[dict[str, Any]]:
        """List roles, optionally by status (new, kept, skipped, applied)."""
        return [to_dict(r) for r in repo.list(Role, status=status)]

    @mcp.tool()
    @guarded
    def plan_daily(limit: int = DEFAULT_LIMIT) -> dict[str, Any]:
        """Which companies the daily run should work on now (best open roles first) and what each
        still needs: `research` (no contacts yet) and `pattern` (email pattern not confirmed)."""
        plan = _plan_daily(repo, max(1, min(limit, 20)))
        return {"companies": [c.__dict__ for c in plan.companies], "steps": plan.steps()}

    @mcp.tool()
    @guarded
    def list_companies(status: str | None = None) -> list[dict[str, Any]]:
        """List companies, optionally by status (unknown, guessed, confirmed, catch_all)."""
        return [to_dict(c) for c in repo.list(Company, status=status)]

    @mcp.tool()
    @guarded
    def get_company(domain: str) -> dict[str, Any] | None:
        """Get one company by domain, or null."""
        c = repo.get(Company, domain.strip().lower())
        return to_dict(c) if c else None

    @mcp.tool()
    @guarded
    def list_people(
        company_domain: str | None = None, status: str | None = None
    ) -> list[dict[str, Any]]:
        """List people, optionally by company_domain and/or status (found, approved, skipped)."""
        return [to_dict(p) for p in repo.list(Person, company_domain=company_domain, status=status)]

    @mcp.tool()
    @guarded
    def list_messages(
        status: str | None = None, person_id: str | None = None, channel: str | None = None
    ) -> list[dict[str, Any]]:
        """List messages, optionally by status, person_id and/or channel."""
        return [
            to_dict(m)
            for m in repo.list(Message, status=status, person_id=person_id, channel=channel)
        ]

    @mcp.tool()
    @guarded
    def transition_message(
        key: str, to_status: str, gmail_thread_id: str | None = None
    ) -> dict[str, Any]:
        """Move a message (key person_id:channel:step): back to draft, sent -> replied/bounced,
        or stopped. Approving and sending are refused here on purpose: Dharmil approves in the
        app's Outbox screen, and sending happens only from approved rows."""
        if to_status in (MessageStatus.APPROVED, MessageStatus.SENT):
            raise ToolError(
                f"{to_status}: refused. Approvals are made by Dharmil in the app's Outbox screen; "
                "sends are recorded by the app (email) or the outbox MCP (LinkedIn)."
            )
        return to_dict(repo.transition_message(key, to_status, gmail_thread_id=gmail_thread_id))

    @mcp.tool()
    @guarded
    def start_run(
        command: str, args: str | None = None, model: str | None = None, log_path: str | None = None
    ) -> dict[str, Any]:
        """Record a new queued Run. Returns it with its id."""
        data = {"command": command, "args": args, "model": model, "log_path": log_path}
        return to_dict(repo.create_run({k: v for k, v in data.items() if v is not None}))

    @mcp.tool()
    @guarded
    def update_run(run_id: int, data: dict[str, Any]) -> dict[str, Any]:
        """Update a run (status, session_id, turns, cost_usd, error, log_path). Status moves
        queued -> running -> done/failed/stopped; ended_at is set automatically."""
        return to_dict(repo.update_run(run_id, data))

    @mcp.tool()
    @guarded
    def log_lookup(
        provider: str,
        domain: str,
        query: str,
        credits: int,
        result_summary: str | None = None,
        run_id: int | None = None,
    ) -> dict[str, Any]:
        """Append a paid-lookup entry (hunter, apollo, rocketreach) to the ledger. Append-only."""
        data = {
            "provider": provider,
            "domain": domain,
            "query": query,
            "credits": credits,
            "result_summary": result_summary,
            "run_id": run_id,
        }
        return to_dict(repo.append_lookup({k: v for k, v in data.items() if v is not None}))

    @mcp.tool()
    @guarded
    def credits_spent(
        since: str | None = None, domain: str | None = None, provider: str | None = None
    ) -> int:
        """Total lookup credits spent, optionally since an ISO timestamp, for a domain/provider."""
        return repo.credits_spent(since=since, domain=domain, provider=provider)

    return mcp


def main() -> None:
    repo = Repo.open(os.environ.get("OUTREACH_DB", "data/outreach.db"))
    build_server(repo).run()


if __name__ == "__main__":
    main()
