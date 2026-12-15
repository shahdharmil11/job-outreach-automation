"""`research` MCP server: page-view budget plus validated recording of found contacts.

Run: `uv run python -m job_outreach.research.mcp_server` (stdio). Uses $OUTREACH_DB for people and
$RESEARCH_DB (default `data/research.db`) for the LinkedIn page-view ledger.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from job_outreach.mcp_server import guarded
from job_outreach.research import record as rec
from job_outreach.research.guard import ViewGuard
from job_outreach.research.search_hook import open_guard
from job_outreach.store import Repo

INSTRUCTIONS = (
    "Context and validated writer for company research. People searches are metered by a hook. "
    "LinkedIn itself is never opened. Record people with record_contacts only; "
    f"at most {rec.MAX_PEOPLE_PER_COMPANY} per company."
)


def build_server(
    repo: Repo, guard: ViewGuard, profile_path: Path = Path("data/profile.md")
) -> MCPServer:
    mcp = MCPServer("research", instructions=INSTRUCTIONS)

    @mcp.tool()
    def views_remaining() -> dict[str, int]:
        """People searches left: `day` is today, `week` is the rolling 30 days."""
        return guard.remaining()

    @mcp.tool()
    @guarded
    def research_context(domain: str) -> dict[str, Any]:
        """Everything needed to research a company: its open roles with requirements and the people
        Jobright links to them, my_profile (the only facts allowed about Dharmil), who is already
        stored, and slots left."""
        profile = profile_path.read_text() if profile_path.is_file() else ""
        return rec.research_context(repo, domain, profile)

    @mcp.tool()
    @guarded
    def record_contacts(company: dict[str, Any], people: list[dict[str, Any]]) -> dict[str, Any]:
        """Store people found for a company. company: {domain, name, linkedin_url?, brief?}.
        people: list of {name, title, url (linkedin.com/in/...), degree? ("1st"/"2nd"/"3rd"), why?,
        type? (hiring_manager|team_member|recruiter|connection|alum), role_key?, rank? (1 = message
        first), note? (LinkedIn note, max 300 characters, saved as a draft)}. Names, ids and
        types are normalised; bad entries come back in `rejected` with a reason."""
        try:
            return rec.record_contacts(repo, company, people)
        except ValueError as exc:
            raise ToolError(str(exc)) from exc

    return mcp


def main() -> None:
    repo = Repo.open(os.environ.get("OUTREACH_DB", "data/outreach.db"))
    profile = Path(os.environ.get("OUTREACH_PROFILE", "data/profile.md"))
    build_server(repo, open_guard(), profile).run()


if __name__ == "__main__":
    main()
