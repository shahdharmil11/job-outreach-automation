import json
from datetime import UTC, datetime

import pytest

from job_outreach.patterns.hook import decide, extract_domain, main
from job_outreach.store import Repo

NOW = datetime(2026, 12, 12, tzinfo=UTC)


@pytest.fixture
def repo():
    r = Repo.open(":memory:", now=lambda: NOW)
    yield r
    r.close()


def test_extract_domain_variants():
    assert extract_domain({"domain": "Acme.com"}) == "acme.com"
    assert extract_domain({"organization_domain": "acme.com", "first_name": "A"}) == "acme.com"
    assert extract_domain({"email": "x@acme.com"}) == "acme.com"
    assert extract_domain({"url": "https://www.acme.com/about"}) == "acme.com"
    assert extract_domain({"name": "Jane"}) is None


def test_decide_allows_then_blocks(repo):
    payload = {"tool_name": "mcp__Hunter__domain_search", "tool_input": {"domain": "acme.com"}}
    assert decide(payload, repo) is None
    for p in ("hunter", "apollo"):
        repo.append_lookup({"provider": p, "domain": "acme.com", "query": "q", "credits": 1})
    reason = decide(payload, repo)
    assert reason and "acme.com" in reason


def test_main_exit_codes(repo, capsys):
    ok = json.dumps({"tool_name": "t", "tool_input": {"domain": "acme.com"}})
    assert main(ok, repo) == 0
    for i in range(10):
        repo.append_lookup(
            {"provider": "hunter", "domain": f"c{i}.com", "query": "q", "credits": 1}
        )
    assert main(ok, repo) == 2
    assert "daily" in capsys.readouterr().err
    assert main("not json", repo) == 2  # fail closed


def test_linkedin_and_freemail_do_not_hide_company(repo):
    ti = {"linkedin_url": "https://www.linkedin.com/in/x", "organization_domain": "acme.com"}
    assert extract_domain(ti) == "acme.com"
    assert extract_domain({"email": "x@gmail.com"}) is None


def test_bulk_charges_per_record_and_needs_domain(repo):
    for i in range(8):
        repo.append_lookup(
            {"provider": "hunter", "domain": f"c{i}.com", "query": "q", "credits": 1}
        )
    bulk = {"tool_name": "t", "tool_input": {"domain": "a.com", "details": [1, 2, 3]}}
    assert decide(bulk, repo) is not None  # 8 + 3 > 10
    nodomain = {"tool_name": "t", "tool_input": {"details": [1, 2]}}
    assert "bulk" in decide(nodomain, repo)


def test_main_fails_closed_on_unexpected_error(capsys):
    class Boom:
        def credits_spent(self, **kw):
            raise RuntimeError("db gone")

    ok = json.dumps({"tool_name": "t", "tool_input": {"domain": "acme.com"}})
    assert main(ok, Boom()) == 2
