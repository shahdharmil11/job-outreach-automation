"""Draft priority: a fixed, rule-based score so the best drafts show first. No AI, no I/O."""

from __future__ import annotations

from job_outreach.models import (
    Company,
    CompanyStatus,
    ContactType,
    EmailAddress,
    EmailOrigin,
    EmailStatus,
    Message,
    Person,
)
from job_outreach.outbox.compose import find_placeholders

_TYPE_POINTS = {
    ContactType.HIRING_MANAGER: 40,
    ContactType.RECRUITER: 30,
    ContactType.ALUM: 25,
    ContactType.TEAM_MEMBER: 20,
    ContactType.CONNECTION: 15,
}


def draft_priority(
    msg: Message,
    person: Person | None,
    company: Company | None,
    address: EmailAddress | None,
) -> tuple[int, list[str]]:
    """Higher is better. Returns the score and the short reasons behind it."""
    score, reasons = 0, []
    if person is not None:
        score += _TYPE_POINTS.get(person.contact_type, 0)
        reasons.append(person.contact_type.value.replace("_", " "))
        if person.rank is not None:
            score += max(0, 20 - 2 * (person.rank - 1))
            reasons.append(f"rank {person.rank}")
    if msg.channel.value == "email":
        if address is None:
            score -= 50
            reasons.append("no address")
        elif address.status is EmailStatus.BOUNCED:
            score -= 100
            reasons.append("bounced address")
        elif address.status is EmailStatus.VERIFIED:
            score += 20
            reasons.append("verified address")
        elif address.origin is EmailOrigin.LOOKUP:
            score += 15
            reasons.append("looked-up address")
        elif company is not None and company.status is CompanyStatus.CONFIRMED:
            score += 5
            reasons.append("pattern address")
    if find_placeholders(msg.body) or find_placeholders(msg.subject or ""):
        score -= 30
        reasons.append("needs edits")
    return score, reasons
