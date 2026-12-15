"""Deterministic role score (0..1) with a human-readable reason. Defaults follow plan decision 9."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Prefs:
    # Amazon family, excluded during the cooldown (editable in Settings later).
    excluded_companies: frozenset[str] = frozenset(
        {"amazon", "aws", "amazon web services", "audible", "twitch", "zappos", "whole foods"}
    )
    excluded_domain_words: tuple[str, ...] = ("amazon", "twitch.tv", "audible.com", "zappos.com")
    engineering_terms: tuple[str, ...] = (
        r"software", r"engineer", r"developer", r"\bsde\b", r"\bswe\b", r"backend",
        r"full[- ]?stack",
        r"machine learning", r"\bml\b", r"\bai\b", r"data engineer", r"devops", r"\bsre\b",
    )  # fmt: skip
    focus_terms: tuple[str, ...] = (
        r"\bai\b", r"\bml\b", r"machine learning", r"\bllm\b", r"infrastructure", r"infra\b",
        r"forward[- ]deployed", r"\bfde\b", r"solutions? (engineer|architect)",
        r"platform", r"distributed", r"cloud", r"backend", r"reliability",
    )  # fmt: skip
    target_terms: tuple[str, ...] = (r"forward[- ]deployed", r"\bfde\b")  # his own job title
    penalised_levels: tuple[str, ...] = ("senior", "staff")


_NON_US = re.compile(
    r"\b(uk|united kingdom|london|canada|toronto|india|bangalore|bengaluru|germany|berlin|"
    r"ireland|dublin|singapore|australia|sydney|europe|emea|apac|israel|netherlands|france)\b",
    re.I,
)


# His Jobright filters leave these out, but some only say so in the requirements.
_RESTRICTED = re.compile(
    r"\bu\.?s\.? (person|citizen)|\bsf-?86\b|\bts/sci\b|security clearance", re.I
)


def _any(patterns: tuple[str, ...], text: str) -> str | None:
    for p in patterns:
        m = re.search(p, text, re.I)
        if m:
            return m.group(0).strip().lower()
    return None


def score_role(role: dict[str, Any], prefs: Prefs | None = None) -> tuple[float, str]:
    prefs = prefs or Prefs()
    company = str(role.get("company", "")).strip().lower()
    domain = str(role.get("company_domain", "")).lower()
    if company in prefs.excluded_companies or any(w in domain for w in prefs.excluded_domain_words):
        return 0.0, f"excluded company ({role.get('company')})"

    restricted = _RESTRICTED.search(f"{role.get('details') or ''} {role.get('summary') or ''}")
    if restricted:
        return 0.0, f"limited to US citizens, US persons or clearance ({restricted.group(0)})"

    title = str(role.get("title", ""))
    location = str(role.get("location") or "")
    score, notes = 0.5, []

    if _any(prefs.engineering_terms, title):
        score += 0.15
    else:
        score -= 0.3
        notes.append("not an engineering title")
    focus = _any(prefs.focus_terms, title)
    if focus:
        score += 0.15
        notes.append(f"focus area ({focus})")
    if _any(prefs.target_terms, title):
        score += 0.1
        notes.append("same job as now")
    level = role.get("level")
    if level in prefs.penalised_levels:
        score -= 0.3
        notes.append(f"{level} level")
    elif level in ("entry", "mid", "intern"):
        score += 0.05
        notes.append(f"{level} level")
    if role.get("remote") is True:
        score += 0.1
    elif not location:
        pass
    elif _NON_US.search(location) and not re.search(r"\b(united states|usa)\b", location, re.I):
        score -= 0.3
        notes.append("outside the US")
    else:
        score += 0.1
    if role.get("liked") is True:
        score += 0.2
        notes.append("liked on Jobright")

    match = role.get("match")
    if match is not None:  # Jobright compared the role with the resume; count it for 40%
        score = 0.6 * min(1.0, max(0.0, score)) + 0.4 * match / 100
        notes.append(f"{match:.0f}% Jobright match")

    score = round(min(1.0, max(0.0, score)), 2)
    return score, "; ".join(notes) or "default match"
