import pytest
from mcp.client import Client

from job_outreach.mcp_server import build_server
from job_outreach.store import Repo

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


async def test_ingest_roles_tool_saves_and_reports():
    repo = Repo.open()
    items = [
        {
            "job_id": "abc12345",
            "job_url": "https://jobright.ai/jobs/info/abc12345",
            "title": "Software Engineer, AI",
            "company": "Stripe",
            "company_url": "https://stripe.com",
            "posted": "just now",
            "liked": True,
        },
        {"title": "no url", "company": "X"},
    ]
    async with Client(build_server(repo)) as c:
        listed = {t.name: t for t in (await c.list_tools()).tools}
        assert "ingest_roles" in listed
        assert "posted" in listed["ingest_roles"].description
        res = await c.call_tool("ingest_roles", {"items": items})
        assert not res.is_error
        out = res.structured_content
    assert out["created"] == 1
    assert len(out["errors"]) == 1
    from job_outreach.models import Role

    assert repo.get(Role, "jobright:abc12345")
