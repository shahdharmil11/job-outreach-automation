"""Pure text rendering for drafts. No I/O."""

from __future__ import annotations

import re
import string
from collections.abc import Mapping

from job_outreach.models import ValidationError

LINKEDIN_INVITE_MAX = 300
_PLACEHOLDER_RE = re.compile(r"\[\[.*?\]\]", re.DOTALL)


def render(template: str, context: Mapping[str, str]) -> str:
    """Fill {field} markers. Unknown fields and attribute/index access are errors, never code."""
    try:
        parsed = list(string.Formatter().parse(template))
    except ValueError as exc:
        raise ValidationError(f"template: {exc}") from None
    for _literal, name, spec, conversion in parsed:
        if name is None:
            continue
        if name not in context or spec or conversion:
            raise ValidationError(
                f"template: {{{name}}} is not a field. Use: {', '.join(sorted(context))}"
            )
    return template.format_map(dict(context))


def find_placeholders(text: str) -> list[str]:
    """Unfilled `[[...]]` markers; a draft containing one must not be approved."""
    return _PLACEHOLDER_RE.findall(text)


def validate_linkedin_invite(text: str) -> None:
    if len(text) > LINKEDIN_INVITE_MAX:
        raise ValidationError(
            f"a LinkedIn invite note is at most {LINKEDIN_INVITE_MAX} characters; "
            f"this one has {len(text)}"
        )
