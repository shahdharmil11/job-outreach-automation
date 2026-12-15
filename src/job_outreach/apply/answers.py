"""Match an application question to a saved answer. Unknown questions return None (never guessed)."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Profile:
    first_name: str
    last_name: str
    email: str
    phone: str
    linkedin: str
    location: str
    github: str = ""
    website: str = ""
    # Saved answers from the tracker's Answers tab (confirmed by Dharmil).
    salary: str = "190000"
    start: str = "Immediately"
    heard_from: str = "LinkedIn"

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()


_EEO = re.compile(
    r"gender|race|ethnicit|hispanic|latino|veteran|disabilit|sexual orientation|pronoun|"
    r"transgender|lgbt",
    re.I,
)


def _pick(options: list[str], want: str) -> str | None:
    """Return the option matching `want` (exact, then prefix, case-insensitive)."""
    w = want.lower()
    for o in options:
        if o.strip().lower() == w:
            return o
    for o in options:
        if o.strip().lower().startswith(w):
            return o
    return None


def _yes_no(options: list[str], yes: bool) -> str | None:
    if not options:
        return "Yes" if yes else "No"
    return _pick(options, "yes" if yes else "no")


def match_answer(
    label: str, kind: str, options: list[str], profile: Profile, *, required: bool = True
) -> str | None:
    q = " ".join(label.lower().split())
    choice = kind in {"radio", "select", "checkbox", "combobox"}

    if _EEO.search(q):
        return None  # EEO answers are Dharmil's to choose; never picked by Claude.

    if re.search(r"sponsor", q):
        return _yes_no(options, False)
    if re.search(r"relocat", q):
        return _yes_no(options, True)
    if re.search(r"travel", q):
        m = re.search(r"(\d+)\s*%", q)
        return _yes_no(options, not m or int(m.group(1)) <= 50)
    if re.search(r"on-?site|in[- ]office|hybrid|commut", q) and (choice or "?" in q):
        return _yes_no(options, True)
    if re.search(r"(previously|ever) (worked|been employed)|worked (here|for|at) .* before", q):
        return _yes_no(options, False)
    if re.search(r"hear about|how did you find|source", q):
        return _pick(options, profile.heard_from) if choice else profile.heard_from
    if re.search(r"salary|compensation expectation|pay expectation", q) and not choice:
        return profile.salary
    if re.search(r"start date|when can you start|earliest .*start|notice period", q) and not choice:
        return profile.start

    if choice:
        return None
    fields: tuple[tuple[str, str], ...] = (
        (r"^(legal )?first name|^given name|preferred first name", profile.first_name),
        (r"^(legal )?last name|^family name|^surname", profile.last_name),
        (r"^(full |legal )?name\*?$|^full name", profile.full_name),
        (r"e-?mail", profile.email),
        (r"phone|mobile", profile.phone),
        (r"linkedin", profile.linkedin),
        (r"github", profile.github),
        (r"website|portfolio|personal site", profile.website),
        (r"^(current )?location|city", profile.location),
    )
    for pattern, value in fields:
        if re.search(pattern, q):
            return value or None
    return None
