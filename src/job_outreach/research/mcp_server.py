"""`research` MCP server: page-view budget plus validated recording of found contacts.

Run: `uv run python -m job_outreach.research.mcp_server` (stdio). Uses $OUTREACH_DB for people and
$RESEARCH_DB (default `data/research.db`) for the LinkedIn page-view ledger.
"""

from __future__ import annotations

import os
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from job_outreach.mcp_server import guarded
from job_outreach.research import record as rec
from job_outreach.research.guard import ViewGuard
from job_outreach.store import Repo

INSTRUCTIONS = (
    "Rate limiter and validated writer for LinkedIn research. Call reserve_views before opening "
    "LinkedIn pages; stop researching when it grants 0. Record people with record_contacts only; "
    f"at most {rec.MAX_PEOPLE_PER_COMPANY} per company."
)


def build_server(repo: Repo, guard: ViewGuard) -> MCPServer:
    mcp = MCPServer("research", instructions=INSTRUCTIONS)

    @mcp.tool()
    def views_remaining() -> dict[str, int]:
        """LinkedIn page views left today and this rolling week."""
        return guard.remaining()

    @mcp.tool()
    def reserve_views(n: int) -> dict[str, Any]:
        """Reserve n LinkedIn page views (profile/search pages) BEFORE opening them. Returns how
        many were granted; if 0, stop and report that the budget is spent."""
        return {"granted": guard.reserve(n), **guard.remaining()}

    @mcp.tool()
    @guarded
    def research_context(domain: str) -> dict[str, Any]:
        """What is already stored for a company domain (company row, people found, slots left)."""
        return rec.research_context(repo, domain)

    @mcp.tool()
    @guarded
    def record_contacts(company: dict[str, Any], people: list[dict[str, Any]]) -> dict[str, Any]:
        """Store people found for a company. company: {domain, name, linkedin_url?}. people: list of
        {name, title, url (linkedin.com/in/...), degree? ("1st"/"2nd"/"3rd"), why?, type?
        (hiring_manager|team_member|recruiter|connection|alum), role_key?}. Names, ids and types are
        normalised; bad entries come back in `rejected` with a reason."""
        try:
            return rec.record_contacts(repo, company, people)
        except ValueError as exc:
            raise ToolError(str(exc)) from exc

    return mcp


def main() -> None:
    repo = Repo.open(os.environ.get("OUTREACH_DB", "data/outreach.db"))
    guard = ViewGuard(os.environ.get("RESEARCH_DB", "data/research.db"))
    build_server(repo, guard).run()


if __name__ == "__main__":
    main()
