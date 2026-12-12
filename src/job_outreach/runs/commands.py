"""Registry of commands a button may start. Nothing outside this list can be run from the app."""

from __future__ import annotations

import re
from dataclasses import dataclass

DOMAIN_RE = re.compile(
    r"^(?=.{4,253}$)[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)*\.[a-z]{2,}$"
)


@dataclass(frozen=True)
class CommandSpec:
    name: str
    label: str
    takes_domain: bool = False
    model: str = "sonnet"
    max_budget_usd: float = 5.0
    # None = claude's default built-ins; a tuple restricts them (--tools), () means none
    builtin_tools: tuple[str, ...] | None = None
    allowed_tools: tuple[
        str, ...
    ] = ()  # per-command tool allow-list, filled in by later workstreams


# Browsing of the signed-in Chrome plus the one ingest write. Built-in tools are limited to Skill
# via --tools, so no Bash/Read/Write/git and no project allow-list can widen it.
COLLECT_ROLES_TOOLS = (
    "Skill",
    "mcp__chrome-devtools__list_pages",
    "mcp__chrome-devtools__select_page",
    "mcp__chrome-devtools__new_page",
    "mcp__chrome-devtools__navigate_page",
    "mcp__chrome-devtools__wait_for",
    "mcp__chrome-devtools__take_snapshot",
    "mcp__chrome-devtools__evaluate_script",
    "mcp__chrome-devtools__click",
    "mcp__chrome-devtools__take_screenshot",
    "mcp__outreach-db__ingest_roles",
    "mcp__outreach-db__list_roles",
)

REGISTRY: dict[str, CommandSpec] = {
    c.name: c
    for c in [
        CommandSpec("daily", "Run daily pipeline", max_budget_usd=15.0),
        CommandSpec(
            "collect-roles",
            "Collect roles",
            builtin_tools=("Skill",),
            allowed_tools=COLLECT_ROLES_TOOLS,
        ),
        CommandSpec("research", "Research company", takes_domain=True),
        CommandSpec("find-pattern", "Find email pattern", takes_domain=True, max_budget_usd=2.0),
        CommandSpec("draft", "Draft outreach"),
        CommandSpec("send", "Send approved"),
    ]
}


def get_command(name: str) -> CommandSpec:
    try:
        return REGISTRY[name]
    except KeyError:
        raise ValueError(f"unknown command: {name!r}") from None


def build_prompt(name: str, arg: str | None) -> str:
    spec = get_command(name)
    arg = (arg or "").strip() or None
    if spec.takes_domain:
        if arg is None or not DOMAIN_RE.match(arg):
            raise ValueError(f"/{name} needs a company domain like stripe.com")
        return f"/{name} {arg}"
    if arg is not None:
        raise ValueError(f"/{name} takes no argument")
    return f"/{name}"
