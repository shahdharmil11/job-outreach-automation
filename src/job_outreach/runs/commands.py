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
    mcp_servers: tuple[str, ...] = ()  # servers from .mcp.json this command gets, and no others
    connectors: bool = False  # also load the claude.ai account connectors (paid lookups)
    browser: bool = False  # needs the app's own Chrome window


# The app runs collect-roles in plain Python (roles/runner.py). These tools are for the terminal.
COLLECT_ROLES_TOOLS = ("mcp__outreach-db__collect_roles", "mcp__outreach-db__list_roles")

# claude.ai connectors are named mcp__claude_ai_<Name>__* when claude runs under his login.
_RR = "mcp__claude_ai_RocketReach__"
RESEARCH_TOOLS = (
    "mcp__research__views_remaining",
    "mcp__research__research_context",
    "mcp__research__record_contacts",
    _RR + "person_search",
    "WebSearch",
    "WebFetch",
)
# No browser at all, and no paid lookups: research finds people, it never buys contact details.
RESEARCH_DENIED = (
    "mcp__chrome-devtools", "mcp__claude-in-chrome",
    _RR + "person_lookup", _RR + "bulk_person_lookup", _RR + "profile_company_lookup",
    _RR + "company_lookup", _RR + "email_verify",
    "WebFetch(domain:linkedin.com)", "WebFetch(domain:www.linkedin.com)",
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
        CommandSpec(
            "daily",
            "Run daily pipeline",
            max_budget_usd=40.0,  # the $75/day limit covers all of Dharmil's Claude use
            mcp_servers=("outreach-db", "research", "email-patterns"),
            connectors=True,
        ),
        CommandSpec(
            "collect-roles",
            "Collect roles",
            builtin_tools=("Skill",),
            allowed_tools=COLLECT_ROLES_TOOLS,
            mcp_servers=("outreach-db",),
            browser=True,
        ),
        CommandSpec(
            "research",
            "Research company",
            takes_domain=True,
            model="opus",  # judging who to ask and writing the notes is the part that matters
            max_budget_usd=5.0,
            mcp_servers=("research",),
            connectors=True,
            allowed_tools=RESEARCH_TOOLS,
            disallowed_tools=RESEARCH_DENIED,
        ),
        CommandSpec(
            "find-pattern",
            "Find email pattern",
            takes_domain=True,
            max_budget_usd=2.0,
            mcp_servers=("email-patterns", "outreach-db"),
            connectors=True,
            allowed_tools=(
                "mcp__email-patterns",
                "mcp__outreach-db",
                "mcp__Hunter",
                "mcp__claude_ai_Hunter",
                _RR + "person_lookup",
                _RR + "check_person_status",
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
            mcp_servers=("outreach-db",),
            disallowed_tools=("Bash", "Write", "Edit", "NotebookEdit"),
        ),
        CommandSpec(
            "send",
            "Send approved LinkedIn",
            max_budget_usd=3.0,
            builtin_tools=(),
            allowed_tools=SEND_TOOLS,
            mcp_servers=("outbox",),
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
