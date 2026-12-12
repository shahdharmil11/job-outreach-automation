import pytest

from job_outreach.outbox.hook import decide


def ev(tool="navigate", **inp):
    return {"tool_name": f"mcp__claude-in-chrome__{tool}", "tool_input": inp}


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:8000/outbox",
        "http://127.0.0.1:8000/outbox",
        "http://127.1/outbox",
        "http://[::1]:8000/",
        "http://0.0.0.0:8000/",
        "http://LOCALHOST./",
        "http://app.localhost/",
        "localhost:8000/outbox",
        "file:///etc/passwd",
        "http://2130706433/",
        "http://0x7f000001/",
    ],
)
def test_the_app_and_local_files_are_off_limits_to_the_browser_agent(url):
    ok, reason = decide(ev(url=url))
    assert not ok and "approv" in reason.lower()


@pytest.mark.parametrize(
    "url", ["https://www.linkedin.com/in/jane", "https://stripe.com/jobs", "back", "forward"]
)
def test_normal_pages_are_allowed(url):
    assert decide(ev(url=url))[0]


def test_new_tab_is_checked_too():
    assert not decide(ev("tabs_create_mcp", url="http://localhost:8000/outbox"))[0]


def test_unparseable_urls_fail_closed():
    assert not decide(ev(url="http://[::1"))[0]


def test_missing_url_is_allowed_for_blank_tabs():
    assert decide(ev("tabs_create_mcp"))[0]
