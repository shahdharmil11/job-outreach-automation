"""email-patterns MCP: deterministic pattern tools used by /find-pattern."""

from __future__ import annotations

import os
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from job_outreach.models import ValidationError, to_dict
from job_outreach.patterns.core import Sample
from job_outreach.patterns.mx import check_mx
from job_outreach.patterns.service import MxCheck, check_budget, guess_email, resolve_pattern
from job_outreach.store import Repo

INSTRUCTIONS = (
    "Deterministic email-pattern tools. Always call lookup_allowed before a paid lookup and "
    "log_lookup (outreach-db) after it. Samples are people whose real work address you saw."
)


def build_server(repo: Repo, mx_check: MxCheck = check_mx) -> MCPServer:
    mcp = MCPServer("email-patterns", instructions=INSTRUCTIONS)

    @mcp.tool()
    def lookup_allowed(domain: str | None = None, credits: int = 1) -> dict[str, Any]:
        """Is a paid lookup (Hunter/Apollo/RocketReach) allowed now? Caps: 2 credits/company,
        10/day, none if the company's pattern is already confirmed."""
        d = check_budget(repo, domain, credits)
        return {"allowed": d.allowed, "reason": d.reason}

    @mcp.tool()
    def record_samples(
        domain: str, company_name: str, samples: list[dict[str, str]]
    ) -> dict[str, Any]:
        """Infer the company's email pattern from known addresses and save it. Each sample is
        {first, last, email}. Confirmed needs 2 agreeing samples; also checks MX."""
        try:
            parsed = [Sample(s["first"], s["last"], s["email"]) for s in samples]
            return to_dict(resolve_pattern(repo, domain, company_name, parsed, mx_check))
        except KeyError as e:
            raise ToolError(f"each sample needs first, last, email (missing {e})") from None
        except ValidationError as e:
            raise ToolError(str(e)) from None

    @mcp.tool()
    def guess_address(domain: str, first: str, last: str) -> str:
        """Candidate email for a person from the company's saved pattern (a guess until the
        company is confirmed)."""
        try:
            return guess_email(repo, domain, first, last)
        except (ValidationError, ValueError) as e:
            raise ToolError(str(e)) from None

    return mcp


def main() -> None:
    repo = Repo.open(os.environ.get("OUTREACH_DB", "data/outreach.db"))
    build_server(repo).run()


if __name__ == "__main__":
    main()
