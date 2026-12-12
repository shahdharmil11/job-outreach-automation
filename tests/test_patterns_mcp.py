from datetime import UTC, datetime

import pytest
from mcp.client import Client

from job_outreach.patterns.mcp_server import build_server
from job_outreach.store import Repo

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def server():
    repo = Repo.open(":memory:", now=lambda: datetime(2026, 12, 12, tzinfo=UTC))
    yield build_server(repo, mx_check=lambda d: True)
    repo.close()


async def test_flow(server):
    async with Client(server) as c:
        names = {t.name for t in (await c.list_tools()).tools}
        assert {"lookup_allowed", "record_samples", "guess_address"} <= names
        r = await c.call_tool("lookup_allowed", {"domain": "acme.com"})
        assert r.structured_content["allowed"] is True
        samples = [
            {"first": "Jane", "last": "Doe", "email": "jane.doe@acme.com"},
            {"first": "Bo", "last": "Li", "email": "bo.li@acme.com"},
        ]
        r = await c.call_tool(
            "record_samples", {"domain": "acme.com", "company_name": "Acme", "samples": samples}
        )
        assert r.structured_content["status"] == "confirmed"
        r = await c.call_tool("guess_address", {"domain": "acme.com", "first": "Al", "last": "Wu"})
        assert "al.wu@acme.com" in str(r.content)
        r = await c.call_tool("lookup_allowed", {"domain": "acme.com"})
        assert r.structured_content["allowed"] is False


async def test_guess_without_pattern_is_tool_error(server):
    async with Client(server) as c:
        r = await c.call_tool("guess_address", {"domain": "x.com", "first": "A", "last": "B"})
        assert r.is_error
        assert "no email pattern" in str(r.content)


async def test_bad_sample_is_tool_error(server):
    async with Client(server) as c:
        r = await c.call_tool(
            "record_samples", {"domain": "x.com", "company_name": "X", "samples": [{"first": "A"}]}
        )
        assert r.is_error
