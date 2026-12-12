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
    disallowed_tools: tuple[str, ...] = ()  # hard deny: wins over any settings allow rule
    chrome: bool = False  # start claude with --chrome (Claude in Chrome), only for sending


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


# Read-only browser: no click/fill/type/evaluate, so research cannot invite or message anyone.
_CDP = "mcp__chrome-devtools__"
RESEARCH_TOOLS = (
    *(_CDP + t for t in ("list_pages", "new_page", "select_page", "navigate_page")),
    *(_CDP + t for t in ("take_snapshot", "wait_for", "close_page")),
    "mcp__research__views_remaining",
    "mcp__research__research_context",
    "mcp__research__record_contacts",
    "mcp__outreach-db__list_roles",
    "mcp__outreach-db__list_companies",
    "mcp__outreach-db__get_company",
    "mcp__outreach-db__list_people",
    "WebSearch",
    "WebFetch",
)

RESEARCH_DENIED = (
    *(
        _CDP + t
        for t in (
            "click", "click_at", "hover", "drag", "fill", "fill_form", "type_text", "press_key",
            "upload_file", "handle_dialog", "evaluate_script", "emulate",
        )
    ),
    "Bash", "Write", "Edit", "NotebookEdit",
)  # fmt: skip

# Sending: the outbox MCP's queue plus the minimum browser tools. No shell, no file writes, no
# page scripting, no network inspection; the queue itself enforces approval and caps.
_CIC = "mcp__claude-in-chrome__"
SEND_TOOLS = (
    "mcp__outbox__linkedin_queue",
    "mcp__outbox__mark_linkedin_sent",
    *(_CIC + t for t in ("tabs_context_mcp", "tabs_create_mcp", "navigate", "computer")),
    *(_CIC + t for t in ("find", "read_page", "get_page_text", "form_input")),
)
SEND_DENIED = (
    *(_CIC + t for t in ("javascript_tool", "read_network_requests", "read_console_messages")),
    *(_CIC + t for t in ("upload_image", "gif_creator", "resize_window")),
    "Bash", "Write", "Edit", "NotebookEdit", "WebFetch", "WebSearch",
)  # fmt: skip

DRAFT_TOOLS = (
    "mcp__outreach-db__list_people",
    "mcp__outreach-db__list_messages",
    "mcp__outreach-db__get_company",
    "mcp__outreach-db__list_roles",
    "mcp__outreach-db__upsert_message",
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
        CommandSpec(
            "research",
            "Research company",
            takes_domain=True,
            max_budget_usd=4.0,
            allowed_tools=RESEARCH_TOOLS,
            disallowed_tools=RESEARCH_DENIED,
        ),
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
        CommandSpec(
            "draft",
            "Polish drafts",
            max_budget_usd=2.0,
            builtin_tools=(),
            allowed_tools=DRAFT_TOOLS,
            disallowed_tools=("Bash", "Write", "Edit", "NotebookEdit"),
        ),
        CommandSpec(
            "send",
            "Send approved LinkedIn",
            max_budget_usd=3.0,
            builtin_tools=(),
            allowed_tools=SEND_TOOLS,
            disallowed_tools=SEND_DENIED,
            chrome=True,
        ),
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
