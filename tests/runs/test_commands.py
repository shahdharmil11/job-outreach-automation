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
