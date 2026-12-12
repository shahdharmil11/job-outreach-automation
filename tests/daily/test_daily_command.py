from pathlib import Path

from job_outreach.daily.runner import DAILY_STEPS

ROOT = Path(__file__).resolve().parents[2]


def test_daily_command_never_sends_or_approves():
    text = (ROOT / ".claude/commands/daily.md").read_text()
    for must in ("plan_daily", "/collect-roles", "/research", "/find-pattern", "never approves"):
        assert must in text, must
    for banned in ("/send", "transition_message", "send_email"):
        assert banned not in text, banned


def test_daily_steps_are_registered_commands_and_exclude_send():
    from job_outreach.runs.commands import REGISTRY

    assert set(DAILY_STEPS) <= set(REGISTRY)
    assert not any(REGISTRY[c].chrome for c in DAILY_STEPS)  # no Claude in Chrome in /daily
