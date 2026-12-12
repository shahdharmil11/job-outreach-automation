import json
from pathlib import Path

import pytest

from job_outreach.plugin import build_marketplace, build_plugin

ROOT = Path(__file__).resolve().parents[2]
PLUGIN = ROOT / "plugin" / "job-outreach"


def tree(base: Path) -> dict[str, str]:
    return {str(p.relative_to(base)): p.read_text() for p in sorted(base.rglob("*")) if p.is_file()}


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    dest = tmp_path_factory.mktemp("plugin") / "job-outreach"
    build_plugin(ROOT, dest)
    return dest


def test_committed_plugin_is_up_to_date(built):
    assert tree(PLUGIN) == tree(built), "run: uv run python -m job_outreach.plugin"


def test_marketplace_points_at_the_plugin():
    mk = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text())
    assert mk == build_marketplace()
    assert mk["plugins"][0]["source"] == "./plugin/job-outreach"


def test_manifest(built):
    m = json.loads((built / ".claude-plugin/plugin.json").read_text())
    assert m["name"] == "job-outreach" and m["version"] and m["description"]


def test_ships_all_commands_and_skills(built):
    cmds = {p.name for p in (built / "commands").glob("*.md")}
    assert {"daily.md", "collect-roles.md", "research.md", "find-pattern.md", "send.md",
            "draft.md"} <= cmds  # fmt: skip
    assert (built / "skills/jobright-collect/SKILL.md").exists()
    assert (built / "skills/email-pattern/SKILL.md").exists()


def test_hooks_cover_every_project_hook_and_fail_closed(built):
    mine = json.loads((built / "hooks/hooks.json").read_text())["hooks"]
    src = json.loads((ROOT / ".claude/settings.json").read_text())["hooks"]
    for event, groups in src.items():
        assert [g["matcher"] for g in mine[event]] == [g["matcher"] for g in groups]
    for groups in mine.values():
        for g in groups:
            for h in g["hooks"]:
                c = h["command"]
                assert (
                    "CLAUDE_PROJECT_DIR" not in c and '[ -n "$JOB_OUTREACH_HOME" ] || exit 2' in c
                )
    pre = " ".join(h["command"] for g in mine["PreToolUse"] for h in g["hooks"])
    for mod in ("patterns.hook", "research.hook", "outbox.hook", "roles.hook"):
        assert mod in pre


def test_mcp_servers_use_the_install_folder_not_the_cwd(built):
    servers = json.loads((built / ".mcp.json").read_text())["mcpServers"]
    src = json.loads((ROOT / ".mcp.json").read_text())["mcpServers"]
    assert set(servers) == set(src)
    for s in servers.values():
        if s["command"] == "uv":
            assert "--project" in s["args"] and "${JOB_OUTREACH_HOME}" in s["args"]
            for v in s["env"].values():
                assert v.startswith("${JOB_OUTREACH_HOME}/data/")
    assert servers["chrome-devtools"] == src["chrome-devtools"]


def test_no_secrets_or_personal_paths_in_the_plugin(built):
    blob = "\n".join(tree(built).values()).lower()
    for bad in ("client_secret", 'refresh_token":', "/users/", "sdharmil", "secrets/gmail/"):
        assert bad not in blob, bad
