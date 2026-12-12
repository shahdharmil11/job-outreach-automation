from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass

# Most common first; ties in inference resolve to the earlier entry.
PATTERN_CATALOG: tuple[str, ...] = (
    "{first}.{last}",
    "{first}{last}",
    "{f}{last}",
    "{first}",
    "{first}{l}",
    "{first}_{last}",
    "{first}-{last}",
    "{f}.{last}",
    "{last}",
    "{last}.{first}",
    "{last}{f}",
    "{first}.{l}",
    "{f}{l}",
)

GENERIC_MAILBOXES = frozenset(
    {
        "info", "jobs", "careers", "career", "hr", "hello", "contact", "support", "team",
        "recruiting", "recruiter", "talent", "press", "sales", "admin", "help", "noreply",
        "no-reply", "hiring", "people", "office", "mail", "hi",
    }
)  # fmt: skip

MIN_CONFIRM_EVIDENCE = 2
MIN_CONFIRM_CONFIDENCE = 0.8

_NON_ALNUM = re.compile(r"[^a-z0-9]")


def normalize_name(name: str) -> str:
    folded = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return _NON_ALNUM.sub("", folded.lower())


def render(pattern: str, first: str, last: str) -> str:
    f, la = normalize_name(first), normalize_name(last)
    if not f or not la:
        raise ValueError("first and last name must contain letters or digits")
    return (
        pattern.replace("{first}", f)
        .replace("{last}", la)
        .replace("{f}", f[0])
        .replace("{l}", la[0])
    )


def candidate_address(pattern: str, first: str, last: str, domain: str) -> str:
    return f"{render(pattern, first, last)}@{domain.strip().lower()}"


@dataclass(frozen=True)
class Sample:
    first: str
    last: str
    email: str


@dataclass(frozen=True)
class InferenceResult:
    pattern: str | None
    evidence: int  # samples that match `pattern`
    considered: int  # usable samples (right domain, not a generic mailbox)
    confidence: float | None  # evidence / considered
    status: str  # "unknown" | "guessed" | "confirmed"


def _usable(domain: str, samples: Iterable[Sample]) -> list[tuple[Sample, str]]:
    out = []
    seen: set[str] = set()
    for sample in samples:
        email = sample.email.strip().lower()
        local, _, dom = email.partition("@")
        if dom != domain or not local or local in GENERIC_MAILBOXES or email in seen:
            continue
        seen.add(email)
        if not normalize_name(sample.first) or not normalize_name(sample.last):
            continue
        out.append((sample, local))
    return out


def infer_pattern(domain: str, samples: Iterable[Sample]) -> InferenceResult:
    """Pick the catalog pattern that explains the most known addresses at `domain`.

    `confirmed` needs >= 2 matching samples and >= 80% agreement (mirrors the Company rule);
    one matching sample is only `guessed`.
    """
    domain = domain.strip().lower()
    usable = _usable(domain, samples)
    best: tuple[int, str] | None = None
    for pattern in PATTERN_CATALOG:
        hits = sum(render(pattern, s.first, s.last) == local for s, local in usable)
        if hits and (best is None or hits > best[0]):
            best = (hits, pattern)
    if best is None:
        return InferenceResult(None, 0, len(usable), None, "unknown")
    hits, pattern = best
    confidence = hits / len(usable)
    confirmed = hits >= MIN_CONFIRM_EVIDENCE and confidence >= MIN_CONFIRM_CONFIDENCE
    return InferenceResult(
        pattern, hits, len(usable), confidence, "confirmed" if confirmed else "guessed"
    )
