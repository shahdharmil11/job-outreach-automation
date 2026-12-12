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
    allowed_tools: tuple[
        str, ...
    ] = ()  # per-command tool allow-list, filled in by later workstreams


REGISTRY: dict[str, CommandSpec] = {
    c.name: c
    for c in [
        CommandSpec("daily", "Run daily pipeline", max_budget_usd=15.0),
        CommandSpec("collect-roles", "Collect roles"),
        CommandSpec("research", "Research company", takes_domain=True),
        CommandSpec(
            "find-pattern",
            "Find email pattern",
            takes_domain=True,
            max_budget_usd=2.0,
            allowed_tools=(
                "mcp__email-patterns",
                "mcp__outreach-db",
                "mcp__Hunter",
                "mcp__Apollo_io__apollo_people_match",
                "mcp__Apollo_io__apollo_organizations_enrich",
                "mcp__RocketReach__person_lookup",
                "Skill",
                "WebFetch",
                "WebSearch",
            ),
        ),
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
