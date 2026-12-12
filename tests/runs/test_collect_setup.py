"""The /collect-roles wiring: registry tools, MCP config and the command/skill files exist."""

import json
from pathlib import Path

from job_outreach.runs.commands import get_command

ROOT = Path(__file__).resolve().parents[2]


def test_collect_roles_tools_are_a_tight_allow_list():
    tools = get_command("collect-roles").allowed_tools
    assert "mcp__outreach-db__ingest_roles" in tools
    assert "mcp__chrome-devtools__evaluate_script" in tools
    assert not any(t.startswith(("Bash", "Write", "Edit")) for t in tools)
    # nothing that writes other entities
    assert not any("upsert_" in t or "transition_message" in t for t in tools)


def test_chrome_devtools_mcp_attaches_to_signed_in_chrome():
    cfg = json.loads((ROOT / ".mcp.json").read_text())["mcpServers"]
    assert "outreach-db" in cfg
    args = cfg["chrome-devtools"]["args"]
    assert "--autoConnect" in args
    assert any(a.startswith("chrome-devtools-mcp@") for a in args)


def test_command_and_skill_files_exist_and_agree():
    command = (ROOT / ".claude/commands/collect-roles.md").read_text()
    skill = (ROOT / ".claude/skills/jobright-collect/SKILL.md").read_text()
    assert "jobright-collect" in command
    assert skill.startswith("---\nname: jobright-collect\n")
    assert "ingest_roles" in skill
    for rule in ("Never enter passwords", "Past 24 hours", "Liked"):
        assert rule in skill


def test_project_mcp_servers_are_pre_approved_for_headless_runs():
    settings = json.loads((ROOT / ".claude/settings.json").read_text())
    assert {"outreach-db", "chrome-devtools"} <= set(settings["enabledMcpjsonServers"])
