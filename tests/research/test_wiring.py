import json
from pathlib import Path

from job_outreach.runs.commands import get_command

ROOT = Path(__file__).resolve().parents[2]


def test_research_command_is_read_only_in_the_browser():
    tools = get_command("research").allowed_tools
    assert "mcp__chrome-devtools__navigate_page" in tools
    assert "mcp__chrome-devtools__take_snapshot" in tools
    assert "mcp__research__record_contacts" in tools
    for banned in ("click", "fill", "type_text", "press_key", "evaluate_script", "upload_file"):
        assert not any(t.endswith("__" + banned) for t in tools), banned
    assert not any(t in ("Bash", "Write", "Edit") for t in tools)


def test_mcp_json_registers_servers():
    servers = json.loads((ROOT / ".mcp.json").read_text())["mcpServers"]
    assert {"outreach-db", "research", "chrome-devtools"} <= set(servers)
    assert "--autoConnect" in servers["chrome-devtools"]["args"]


def test_settings_enable_project_mcp_servers():
    s = json.loads((ROOT / ".claude/settings.json").read_text())
    assert {"research", "chrome-devtools"} <= set(s["enabledMcpjsonServers"])


def test_slash_command_exists_and_enforces_rules():
    text = (ROOT / ".claude/commands/research.md").read_text()
    for must in ("hook", "record_contacts", "$ARGUMENTS", "never click", "CAPTCHA"):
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
    for t in ("click", "fill", "evaluate_script", "press_key"):
        assert f"mcp__chrome-devtools__{t}" in denied
    assert "Bash" in denied


def test_settings_hook_meters_navigation():
    s = json.loads((ROOT / ".claude/settings.json").read_text())
    h = next(h for h in s["hooks"]["PreToolUse"] if "navigate_page" in h["matcher"])
    assert "navigate_page" in h["matcher"] and "new_page" in h["matcher"]
    assert "job_outreach.research.hook" in h["hooks"][0]["command"]


def test_chrome_devtools_version_is_pinned():
    args = json.loads((ROOT / ".mcp.json").read_text())["mcpServers"]["chrome-devtools"]["args"]
    assert any(a.startswith("chrome-devtools-mcp@") and "latest" not in a for a in args)
