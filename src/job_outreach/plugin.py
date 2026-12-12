"""Package the project's commands, skills, hooks and MCP servers as a Claude Code plugin.

`uv run python -m job_outreach.plugin` regenerates `plugin/job-outreach/` and the marketplace
file from `.claude/` and `.mcp.json`, so the plugin never drifts (a test fails if it does).
The Python code stays in this repo: the plugin finds it through JOB_OUTREACH_HOME (the clone's
folder), and its hooks fail closed (exit 2) when that variable is not set.
"""

from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path

NAME = "job-outreach"
VERSION = "0.1.0"
HOME = "${JOB_OUTREACH_HOME}"
_HOOK_CD = 'cd "$CLAUDE_PROJECT_DIR"'
# exit 2 (blocking) when unset: a failed `${VAR:?}` would exit 1, which lets the call proceed
_PLUGIN_CD = '[ -n "$JOB_OUTREACH_HOME" ] || exit 2; cd "$JOB_OUTREACH_HOME"'


def _dump(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n")


def _hooks(src: dict) -> dict:
    out: dict[str, list] = {}
    for event, groups in src.items():
        out[event] = [
            {
                **g,
                "hooks": [
                    {**h, "command": h["command"].replace(_HOOK_CD, _PLUGIN_CD)} for h in g["hooks"]
                ],
            }
            for g in groups
        ]
    return out


def _mcp(src: dict) -> dict:
    servers: dict[str, dict] = {}
    for name, s in src.items():
        s = json.loads(json.dumps(s))
        if s["command"] == "uv":
            s["args"] = ["run", "--quiet", "--project", HOME, *s["args"][2:]]
            s["env"] = {
                k: re.sub(r"^data/", f"{HOME}/data/", v) for k, v in s.get("env", {}).items()
            }
        servers[name] = s
    return servers


def build_plugin(root: Path, dest: Path) -> None:
    if dest.exists():
        shutil.rmtree(dest)
    _dump(
        dest / ".claude-plugin/plugin.json",
        {
            "name": NAME,
            "version": VERSION,
            "description": "Job outreach pipeline: collect roles, research, email patterns, "
            "drafts and approved sending. Needs JOB_OUTREACH_HOME (see SETUP.md).",
        },
    )
    for f in sorted((root / ".claude/commands").glob("*.md")):
        (dest / "commands").mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dest / "commands" / f.name)
    for f in sorted((root / ".claude/skills").glob("*/SKILL.md")):
        (dest / "skills" / f.parent.name).mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dest / "skills" / f.parent.name / "SKILL.md")
    settings = json.loads((root / ".claude/settings.json").read_text())
    _dump(dest / "hooks/hooks.json", {"hooks": _hooks(settings["hooks"])})
    mcp = json.loads((root / ".mcp.json").read_text())
    _dump(dest / ".mcp.json", {"mcpServers": _mcp(mcp["mcpServers"])})


def build_marketplace() -> dict:
    return {
        "name": "job-outreach-local",
        "owner": {"name": "Dharmil"},
        "plugins": [
            {
                "name": NAME,
                "source": f"./plugin/{NAME}",
                "description": "Job outreach pipeline for Claude Code",
            }
        ],
    }


def main(root: Path | None = None) -> None:
    root = root or Path.cwd()
    build_plugin(root, root / "plugin" / NAME)
    _dump(root / ".claude-plugin/marketplace.json", build_marketplace())
    print(f"wrote plugin/{NAME} and .claude-plugin/marketplace.json", file=sys.stderr)


if __name__ == "__main__":
    main()
