import json
import re
from pathlib import Path

from job_outreach.runs.commands import get_command

ROOT = Path(__file__).resolve().parents[2]


def test_research_command_has_no_browser_and_no_paid_lookup():
    spec = get_command("research")
    assert "mcp__research__record_contacts" in spec.allowed_tools
    assert "mcp__claude_ai_RocketReach__person_search" in spec.allowed_tools
    assert not any("chrome" in t or t.endswith("_lookup") for t in spec.allowed_tools)
    assert not any(t in ("Bash", "Write", "Edit") for t in spec.allowed_tools)
    assert "chrome-devtools" not in spec.mcp_servers and not spec.chrome and not spec.browser


def test_mcp_json_registers_servers():
    servers = json.loads((ROOT / ".mcp.json").read_text())["mcpServers"]
    assert {"outreach-db", "research", "chrome-devtools"} <= set(servers)
    assert "http://127.0.0.1:9333" in servers["chrome-devtools"]["args"]


def test_settings_enable_project_mcp_servers():
    s = json.loads((ROOT / ".claude/settings.json").read_text())
    assert {"research", "chrome-devtools"} <= set(s["enabledMcpjsonServers"])


def test_slash_command_exists_and_enforces_rules():
    text = (ROOT / ".claude/commands/research.md").read_text()
    for must in (
        "Never open linkedin.com",
        "record_contacts",
        "$ARGUMENTS",
        "Never send",
        "my_profile",
    ):
        assert must in text, must


def test_research_run_hard_denies_mutating_tools():
    from job_outreach.runs.models import Run, RunStatus
    from job_outreach.runs.runner import build_argv

    run = Run(
        id=1, command="research", arg="stripe.com", model="sonnet",
        status=RunStatus.RUNNING, queued_at="t", started_at="t",
    )  # fmt: skip
    argv = build_argv("claude", run)
    denied = argv[argv.index("--disallowedTools") + 1 :]
    assert {"mcp__chrome-devtools", "mcp__claude-in-chrome", "Bash"} <= set(denied)
    assert "WebFetch(domain:www.linkedin.com)" in denied
    assert "mcp__claude_ai_RocketReach__person_lookup" in denied


def test_budget_hooks_match_the_account_connector_names():
    s = json.loads((ROOT / ".claude/settings.json").read_text())["hooks"]["PreToolUse"]

    def hooks_for(tool):
        return " ".join(
            h["command"] for g in s if re.fullmatch(g["matcher"], tool) for h in g["hooks"]
        )

    for prefix in ("mcp__", "mcp__claude_ai_"):
        for tool in ("RocketReach__person_lookup", "RocketReach__company_lookup", "Hunter__search"):
            assert "patterns.hook" in hooks_for(prefix + tool), prefix + tool
        assert "research.search_hook" in hooks_for(prefix + "RocketReach__person_search")
        assert "patterns.hook" not in hooks_for(prefix + "RocketReach__person_search")


def test_settings_hook_meters_navigation():
    s = json.loads((ROOT / ".claude/settings.json").read_text())
    h = next(h for h in s["hooks"]["PreToolUse"] if "navigate_page" in h["matcher"])
    assert "navigate_page" in h["matcher"] and "new_page" in h["matcher"]
    assert "job_outreach.research.hook" in h["hooks"][0]["command"]


def test_chrome_devtools_version_is_pinned():
    args = json.loads((ROOT / ".mcp.json").read_text())["mcpServers"]["chrome-devtools"]["args"]
    assert any(a.startswith("chrome-devtools-mcp@") and "latest" not in a for a in args)
