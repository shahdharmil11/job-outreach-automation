import json
from pathlib import Path

from job_outreach.runs.models import Run, RunStatus
from job_outreach.runs.runner import build_env

ROOT = Path(__file__).resolve().parents[2]


def test_runner_tells_hooks_which_command_is_running():
    run = Run(id=1, command="collect-roles", arg=None, model="sonnet",
              status=RunStatus.RUNNING, queued_at="x")  # fmt: skip
    assert build_env(run)["OUTREACH_COMMAND"] == "collect-roles"


def test_settings_run_the_jobright_hook_on_chrome_navigation():
    hooks = json.loads((ROOT / ".claude/settings.json").read_text())["hooks"]["PreToolUse"]
    group = next(g for g in hooks if "chrome-devtools__(navigate_page|new_page)" in g["matcher"])
    cmds = [h["command"] for h in group["hooks"]]
    assert any("job_outreach.roles.hook" in c and "exit 2" in c for c in cmds)
    assert any("job_outreach.research.hook" in c for c in cmds)  # LinkedIn budget stays


def test_settings_check_page_scripts_without_spending_linkedin_views():
    hooks = json.loads((ROOT / ".claude/settings.json").read_text())["hooks"]["PreToolUse"]
    (group,) = [g for g in hooks if g["matcher"].endswith("evaluate_script")]
    cmds = [h["command"] for h in group["hooks"]]
    assert cmds == [c for c in cmds if "job_outreach.roles.hook" in c and "exit 2" in c]
