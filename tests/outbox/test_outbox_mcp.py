import json

import pytest
from mcp.client import Client
from outbox_helpers import add_person

from job_outreach.models import Message, MessageStatus
from job_outreach.outbox.mcp_server import build_server

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


async def call(server, tool, args=None):
    async with Client(server) as c:
        return await c.call_tool(tool, args or {})


async def test_only_send_tools_exist(box):
    async with Client(build_server(box)) as c:
        names = {t.name for t in (await c.list_tools()).tools}
    assert names == {"linkedin_queue", "mark_linkedin_sent"}


async def test_queue_lists_only_approved_rows_with_what_to_send(box, repo):
    add_person(repo, "jane")
    add_person(repo, "rick")
    box.create_drafts()
    box.approve("jane:linkedin_invite:0")
    res = await call(build_server(box), "linkedin_queue")
    data = json.loads(res.content[0].text)
    assert [r["key"] for r in data["items"]] == ["jane:linkedin_invite:0"]
    row = data["items"][0]
    assert row["linkedin_url"] == "https://www.linkedin.com/in/jane"
    assert row["text"].startswith("Hi Jane")
    assert row["kind"] == "invite"
    assert data["remaining_today"] == 15


async def test_mark_sent_records_it(box, repo):
    add_person(repo, "jane")
    box.create_drafts()
    box.approve("jane:linkedin_invite:0")
    res = await call(build_server(box), "mark_linkedin_sent", {"key": "jane:linkedin_invite:0"})
    assert not res.is_error
    assert repo.get(Message, "jane:linkedin_invite:0").status is MessageStatus.SENT


async def test_mark_sent_refuses_unapproved_with_a_readable_error(box, repo):
    add_person(repo, "jane")
    box.create_drafts()
    res = await call(build_server(box), "mark_linkedin_sent", {"key": "jane:linkedin_invite:0"})
    assert res.is_error and "approved" in res.content[0].text
