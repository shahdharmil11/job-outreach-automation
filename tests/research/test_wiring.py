import json
from pathlib import Path

from job_outreach.runs.commands import get_command

ROOT = Path(__file__).resolve().parents[2]


def test_research_command_is_read_only_in_the_browser():
    tools = get_command("research").allowed_tools
    assert "mcp__chrome-devtools__navigate_page" in tools
    assert "mcp__chrome-devtools__take_snapshot" in tools
    assert "mcp__research__reserve_views" in tools and "mcp__research__record_contacts" in tools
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
    for must in ("reserve_views", "record_contacts", "$ARGUMENTS", "never click", "CAPTCHA"):
        assert must in text, must
