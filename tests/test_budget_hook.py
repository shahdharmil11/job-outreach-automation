import json
from datetime import UTC, datetime

import pytest

from job_outreach.patterns.hook import decide, extract_domain, main, record_spend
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


def _post(tool, tool_input, response=None):
    return {"tool_name": tool, "tool_input": tool_input, "tool_response": response or {}}


def test_record_spend_logs_provider_domain_and_credits(repo):
    from job_outreach.patterns.hook import record_spend

    assert record_spend(_post("mcp__Hunter__domain_search", {"domain": "acme.com"}), repo)
    assert record_spend(
        _post("mcp__Apollo_io__apollo_people_bulk_match", {"domain": "acme.com", "d": [1, 2, 3]}),
        repo,
    )
    assert repo.credits_spent(domain="acme.com", provider="hunter") == 1
    assert repo.credits_spent(domain="acme.com", provider="apollo") == 3


def test_record_spend_unknown_domain_counts_toward_daily_cap(repo):
    from job_outreach.patterns.hook import record_spend

    assert record_spend(_post("mcp__RocketReach__person_lookup", {"name": "Jane"}), repo)
    assert repo.credits_spent() == 1


def test_record_spend_skips_errors_and_other_tools(repo):
    from job_outreach.patterns.hook import record_spend

    assert not record_spend(_post("mcp__Hunter__x", {"domain": "a.com"}, {"is_error": True}), repo)
    assert not record_spend(_post("WebFetch", {"url": "https://a.com"}), repo)
    assert repo.credits_spent() == 0


def test_spend_then_pre_hook_blocks_without_agent_logging(repo):
    from job_outreach.patterns.hook import record_spend

    for _ in range(2):
        record_spend(_post("mcp__Hunter__domain_search", {"domain": "acme.com"}), repo)
    pre = {"tool_name": "mcp__Hunter__domain_search", "tool_input": {"domain": "acme.com"}}
    assert "acme.com" in decide(pre, repo)


def test_main_post_never_blocks(repo, capsys):
    from job_outreach.patterns.hook import main_post

    ok = json.dumps(_post("mcp__Hunter__domain_search", {"domain": "acme.com"}))
    assert main_post(ok, repo) == 0
    assert main_post("not json", repo) == 1
    assert "log_lookup" in capsys.readouterr().err


def test_domain_is_read_from_lookup_metadata():
    url = "https://www.linkedin.com/in/jane"
    assert extract_domain({"linkedin_url": url}) is None
    assert extract_domain({"linkedin_url": url, "metadata": {"company_domain": "acme.com"}}) == (
        "acme.com"
    )


def test_uncharged_lookup_is_not_logged(repo):
    call = {"tool_name": "mcp__claude_ai_RocketReach__person_lookup",
            "tool_input": {"metadata": {"company_domain": "acme.com"}}}  # fmt: skip
    missed = "We couldn't find anyone matching that information. No credits were charged."
    assert not record_spend({**call, "tool_response": [{"type": "text", "text": missed}]}, repo)
    assert repo.credits_spent(domain="acme.com") == 0
    assert record_spend({**call, "tool_response": [{"type": "text", "text": "{}"}]}, repo)
    assert repo.credits_spent(domain="acme.com") == 1
