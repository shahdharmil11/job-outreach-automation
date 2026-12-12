from datetime import UTC, datetime

import pytest
from mcp.client import Client

from job_outreach.mcp_server import build_server
from job_outreach.store import Repo

pytestmark = pytest.mark.anyio

ROLE = {
    "source": "jobright",
    "source_job_id": "1",
    "company": "Stripe",
    "company_domain": "stripe.com",
    "title": "SWE",
    "job_url": "https://jobright.ai/jobs/1",
}


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def server():
    repo = Repo.open(":memory:", now=lambda: datetime(2026, 12, 12, tzinfo=UTC))
    yield build_server(repo)
    repo.close()


async def call(server, tool, args):
    async with Client(server) as c:
        return await c.call_tool(tool, args)


async def test_tools_listed(server):
    async with Client(server) as c:
        names = {t.name for t in (await c.list_tools()).tools}
    assert {
        "upsert_role",
        "upsert_company",
        "upsert_person",
        "upsert_email",
        "upsert_message",
        "transition_message",
        "list_roles",
        "list_companies",
        "list_people",
        "list_messages",
        "get_company",
        "start_run",
        "update_run",
        "log_lookup",
        "credits_spent",
    } <= names


async def test_upsert_then_list_roundtrip(server):
    res = await call(server, "upsert_role", {"data": ROLE})
    assert not res.is_error
    res = await call(server, "list_roles", {"status": "new"})
    assert res.structured_content["result"][0]["key"] == "jobright:1"


async def test_invalid_write_is_rejected_with_clear_error(server):
    res = await call(server, "upsert_role", {"data": ROLE | {"score": 9}})
    assert res.is_error
    assert "score" in res.content[0].text


async def test_illegal_transition_is_error(server):
    res = await call(server, "transition_message", {"key": "x:email:0", "to_status": "sent"})
    assert res.is_error


async def test_descriptions_list_fields(server):
    async with Client(server) as c:
        tools = {t.name: t for t in (await c.list_tools()).tools}
    assert "source_job_id" in tools["upsert_role"].description


@pytest.mark.parametrize("target", ["approved", "sent"])
async def test_claude_cannot_approve_or_send_through_the_mcp(server, target):
    res = await call(server, "transition_message", {"key": "x:email:0", "to_status": target})
    assert res.is_error
    assert "Outbox screen" in res.content[0].text


async def test_plan_daily_lists_companies_and_steps(server):
    await call(server, "upsert_company", {"data": {"domain": "stripe.com", "name": "Stripe"}})
    await call(server, "upsert_role", {"data": {**ROLE, "score": 0.8}})
    res = await call(server, "plan_daily", {})
    data = res.structured_content
    assert [c["domain"] for c in data["companies"]] == ["stripe.com"]
    assert data["steps"] == [["research", "stripe.com"], ["find-pattern", "stripe.com"]]
