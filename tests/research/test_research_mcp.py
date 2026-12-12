import json
from datetime import UTC, datetime

import pytest
from mcp.client import Client

from job_outreach.research.guard import ViewGuard
from job_outreach.research.mcp_server import build_server
from job_outreach.store import Repo

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def server():
    now = lambda: datetime(2026, 12, 14, 10, tzinfo=UTC)  # noqa: E731
    repo = Repo.open(":memory:", now=now)
    yield build_server(repo, ViewGuard(":memory:", now=now, daily=5, weekly=50))
    repo.close()


async def call(server, tool, args=None):
    async with Client(server) as c:
        return await c.call_tool(tool, args or {})


def payload(result):
    return json.loads(result.content[0].text)


async def test_tools_listed(server):
    async with Client(server) as c:
        names = {t.name for t in (await c.list_tools()).tools}
    assert names == {"views_remaining", "reserve_views", "research_context", "record_contacts"}


async def test_reserve_views_stops_at_cap(server):
    assert payload(await call(server, "reserve_views", {"n": 3}))["granted"] == 3
    assert payload(await call(server, "reserve_views", {"n": 9}))["granted"] == 2
    r = payload(await call(server, "views_remaining"))
    assert r["day"] == 0


async def test_record_contacts_round_trip(server):
    res = await call(
        server,
        "record_contacts",
        {
            "company": {"domain": "stripe.com", "name": "Stripe"},
            "people": [
                {"name": "Jane Doe", "title": "Engineering Manager", "url": "linkedin.com/in/jd"}
            ],
        },
    )
    out = payload(res)
    assert out["accepted"][0]["contact_type"] == "hiring_manager"
    ctx = payload(await call(server, "research_context", {"domain": "stripe.com"}))
    assert ctx["people_found"] == 1


async def test_record_contacts_error_is_readable(server):
    res = await call(server, "record_contacts", {"company": {"domain": "nope.com"}, "people": []})
    assert res.is_error and "name" in res.content[0].text
