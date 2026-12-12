import json
from datetime import UTC, datetime

from job_outreach.research.guard import ViewGuard
from job_outreach.research.hook import decide

NOW = datetime(2026, 12, 14, 10, tzinfo=UTC)


def guard(daily=2):
    return ViewGuard(":memory:", now=lambda: NOW, daily=daily, weekly=50)


def ev(tool, **inp):
    return {"tool_name": f"mcp__chrome-devtools__{tool}", "tool_input": inp}


def test_non_linkedin_urls_are_free():
    g = guard(1)
    for _ in range(3):
        assert decide(ev("navigate_page", url="https://stripe.com/jobs"), g)[0]
    assert g.remaining()["day"] == 1


def test_linkedin_pages_are_metered_and_blocked_at_cap():
    g = guard(2)
    assert decide(ev("new_page", url="https://www.linkedin.com/in/x"), g)[0]
    assert decide(ev("navigate_page", url="https://linkedin.com/search/results/people/"), g)[0]
    ok, reason = decide(ev("navigate_page", url="https://www.linkedin.com/in/y"), g)
    assert not ok and "budget" in reason


def test_lookalike_hosts_are_not_free_passes_or_misses():
    g = guard(0)
    assert decide(ev("navigate_page", url="https://notlinkedin.com/x"), g)[0]
    assert not decide(ev("navigate_page", url="https://evil.linkedin.com/x"), g)[0]


def test_reload_back_forward_count_as_views():
    assert not decide(ev("navigate_page", type="reload"), guard(0))[0]


def test_malformed_input_fails_closed_for_missing_url_on_new_page():
    assert not decide(ev("new_page"), guard(0))[0]
    assert json.dumps(ev("new_page"))
