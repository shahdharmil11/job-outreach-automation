import json
import subprocess
import sys

import pytest

from job_outreach.roles.hook import decide


def ev(tool="navigate_page", **inp):
    return {"tool_name": f"mcp__chrome-devtools__{tool}", "tool_input": inp}


@pytest.mark.parametrize(
    "url",
    [
        "https://jobright.ai/jobs/recommend",
        "https://www.jobright.ai/jobs/info/abc",
        "HTTPS://JobRight.ai/jobs",
    ],
)
def test_collect_may_open_jobright(url):
    assert decide(ev(url=url), "collect-roles")[0]


@pytest.mark.parametrize(
    "url",
    [
        "https://www.linkedin.com/in/x",
        "https://evil.com/jobright.ai",
        "https://jobright.ai.evil.com/",
        "https://notjobright.ai/",
        "https://user@evil.com:443@jobright.ai/",
        "http://localhost:8000/",
        "file:///etc/passwd",
        "about:blank",
        "javascript:alert(1)",
        "jobright.ai",  # no scheme: refuse rather than guess
        "",
    ],
)
def test_collect_may_not_leave_jobright(url):
    ok, reason = decide(ev(url=url), "collect-roles")
    assert not ok and "jobright.ai" in reason


def test_new_page_without_url_is_refused_but_reload_back_forward_are_fine():
    assert not decide(ev("new_page"), "collect-roles")[0]
    assert decide(ev(type="reload"), "collect-roles")[0]
    assert decide(ev(type="back"), "collect-roles")[0]


def test_other_commands_and_interactive_use_are_not_restricted():
    assert decide(ev(url="https://www.linkedin.com/in/x"), "research")[0]
    assert decide(ev(url="https://stripe.com"), None)[0]
    assert decide(ev(url="https://stripe.com"), "")[0]


def run_hook(command, event):
    env = (
        {"PATH": "/usr/bin:/bin", "OUTREACH_COMMAND": command} if command else {"PATH": "/usr/bin"}
    )
    return subprocess.run(
        [sys.executable, "-m", "job_outreach.roles.hook"],
        input=json.dumps(event), text=True, capture_output=True, env={**env}, check=False,
    )  # fmt: skip


def test_script_exit_codes():
    bad = run_hook("collect-roles", ev(url="https://www.linkedin.com/in/x"))
    assert bad.returncode == 2 and "jobright.ai" in bad.stderr
    assert run_hook("collect-roles", ev(url="https://jobright.ai/x")).returncode == 0


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.com\\.jobright.ai/",
        "https://jobright.ai\\@evil.com/",
        "https://jobright.ai/\n.evil.com",
        "https://jobright.ai:8443/",
    ],
)
def test_backslash_whitespace_and_port_tricks_are_refused(url):
    assert not decide(ev(url=url), "collect-roles")[0]


def script(code):
    return {"tool_name": "mcp__chrome-devtools__evaluate_script", "tool_input": {"function": code}}


@pytest.mark.parametrize(
    "code",
    [
        "() => { location.href = 'https://evil.com' }",
        "() => window.open('https://x.com')",
        "() => fetch('https://evil.com')",
        "() => { document.querySelector('a').href = 'https://evil.com' }",
        "() => history.back()",
    ],
)
def test_page_scripts_that_navigate_or_send_are_refused_while_collecting(code):
    assert not decide(script(code), "collect-roles")[0]


def test_reading_scripts_are_fine_and_other_commands_unrestricted():
    read = "() => [...document.querySelectorAll('a')].map(a => a.href === '' ? 1 : a.href)"
    assert decide(script(read), "collect-roles")[0]
    assert decide(script("() => location.href"), "research")[0]
