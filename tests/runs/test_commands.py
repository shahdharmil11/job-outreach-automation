import pytest

from job_outreach.runs.commands import REGISTRY, build_prompt, get_command


def test_registry_has_the_button_commands():
    assert {"daily", "collect-roles", "research", "find-pattern", "draft", "send"} <= set(REGISTRY)


def test_build_prompt_without_arg():
    assert build_prompt("daily", None) == "/daily"


def test_build_prompt_with_domain_arg():
    assert build_prompt("research", "stripe.com") == "/research stripe.com"


@pytest.mark.parametrize("bad", ["", "a b", "x.com; rm -rf /", "--help", "$(id)", "x" * 300])
def test_domain_arg_is_validated(bad):
    with pytest.raises(ValueError):
        build_prompt("research", bad)


def test_domain_command_requires_arg():
    with pytest.raises(ValueError):
        build_prompt("research", None)


def test_arg_rejected_for_commands_that_take_none():
    with pytest.raises(ValueError):
        build_prompt("daily", "stripe.com")


def test_unknown_command_rejected():
    with pytest.raises(ValueError):
        get_command("rm")


def test_send_command_is_limited_to_the_outbox_and_the_browser():
    spec = get_command("send")
    assert spec.chrome and spec.model == "sonnet"
    assert "mcp__outbox__linkedin_queue" in spec.allowed_tools
    assert "mcp__outbox__mark_linkedin_sent" in spec.allowed_tools
    assert not any(t.startswith("mcp__outreach-db") for t in spec.allowed_tools)
    assert {"Bash", "Write", "Edit"} <= set(spec.disallowed_tools)
    assert "mcp__claude-in-chrome__javascript_tool" in spec.disallowed_tools


def test_draft_command_cannot_send_or_browse():
    spec = get_command("draft")
    assert not spec.chrome
    assert "mcp__outreach-db__upsert_message" in spec.allowed_tools
    assert not any("chrome" in t or "outbox" in t for t in spec.allowed_tools)


def test_send_and_draft_get_no_built_in_tools():
    assert get_command("send").builtin_tools == () and get_command("draft").builtin_tools == ()
