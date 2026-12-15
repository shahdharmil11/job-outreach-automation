"""Domain models: typed, validated, immutable. No I/O here.

Seven entities (see the plan doc): Role, Company, Person, EmailAddress, Message,
Run, LookupEntry. Natural keys make every write idempotent.
"""

from __future__ import annotations

import dataclasses
import re
import types
import typing
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any, ClassVar, TypeVar
from urllib.parse import urlparse


class ValidationError(ValueError):
    """Raised when data does not match the schema. The message is shown to Claude."""


# --- enums -----------------------------------------------------------------


class RoleStatus(StrEnum):
    NEW = "new"
    KEPT = "kept"
    SKIPPED = "skipped"
    APPLIED = "applied"


class CompanyStatus(StrEnum):
    UNKNOWN = "unknown"
    GUESSED = "guessed"
    CONFIRMED = "confirmed"
    CATCH_ALL = "catch_all"


class PatternSource(StrEnum):
    PROVIDER = "provider"
    SAMPLES = "samples"


class ContactType(StrEnum):
    HIRING_MANAGER = "hiring_manager"
    TEAM_MEMBER = "team_member"
    RECRUITER = "recruiter"
    CONNECTION = "connection"
    ALUM = "alum"


class PersonStatus(StrEnum):
    FOUND = "found"
    APPROVED = "approved"
    SKIPPED = "skipped"


class EmailOrigin(StrEnum):
    LOOKUP = "lookup"
    DERIVED = "derived"


class EmailStatus(StrEnum):
    CANDIDATE = "candidate"
    VERIFIED = "verified"
    BOUNCED = "bounced"


class Channel(StrEnum):
    LINKEDIN_INVITE = "linkedin_invite"
    LINKEDIN_DM = "linkedin_dm"
    EMAIL = "email"


class MessageStatus(StrEnum):
    DRAFT = "draft"
    APPROVED = "approved"
    SENT = "sent"
    REPLIED = "replied"
    BOUNCED = "bounced"
    STOPPED = "stopped"


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    STOPPED = "stopped"


class Provider(StrEnum):
    HUNTER = "hunter"
    APOLLO = "apollo"
    ROCKETREACH = "rocketreach"


# --- field validators ------------------------------------------------------

_DOMAIN_RE = re.compile(r"^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}$")
_PLACEHOLDER_RE = re.compile(r"\{(first|last|f|l)\}")
_LITERAL_RE = re.compile(r"^[a-z0-9._-]*$")
_DOMAIN_FIELDS = {"domain", "company_domain"}
_URL_FIELDS = {"job_url", "apply_url", "linkedin_url"}
_TS_FIELDS = {
    "posted_at",
    "found_at",
    "scheduled_at",
    "sent_at",
    "verified_at",
    "pattern_checked_at",
    "started_at",
    "ended_at",
    "at",
}


def _check_domain(name: str, value: str) -> str:
    value = value.strip().lower()
    if not _DOMAIN_RE.match(value):
        raise ValidationError(f"{name}: {value!r} is not a valid domain like 'stripe.com'")
    return value


def _check_url(name: str, value: str) -> str:
    parsed = urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValidationError(f"{name}: {value!r} must be an http(s) URL")
    return value


def _check_ts(name: str, value: str) -> str:
    try:
        datetime.fromisoformat(value)
    except ValueError:
        raise ValidationError(f"{name}: {value!r} is not an ISO-8601 timestamp") from None
    return value


@dataclass(frozen=True, kw_only=True)
class Entity:
    """Base: runs the shared per-field checks, then the entity's own `_check`."""

    def __post_init__(self) -> None:
        for f in dataclasses.fields(self):
            value = getattr(self, f.name)
            if isinstance(value, str):
                if not value.strip():
                    raise ValidationError(f"{f.name}: must not be empty")
                if f.name in _DOMAIN_FIELDS:
                    value = _check_domain(f.name, value)
                elif f.name in _URL_FIELDS:
                    value = _check_url(f.name, value)
                elif f.name in _TS_FIELDS:
                    value = _check_ts(f.name, value)
                object.__setattr__(self, f.name, value)
        self._check()

    def _check(self) -> None:  # overridden
        pass


def _in_range(name: str, value: float | int | None, lo: float, hi: float) -> None:
    if value is not None and not lo <= value <= hi:
        raise ValidationError(f"{name}: {value} must be between {lo} and {hi}")


# --- entities --------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class Role(Entity):
    source: str
    source_job_id: str
    company: str
    company_domain: str
    title: str
    job_url: str
    level: str | None = None
    location: str | None = None
    remote: bool | None = None
    posted_at: str | None = None
    found_at: str | None = None
    liked: bool = False
    apply_url: str | None = None
    ats: str | None = None
    score: float | None = None
    score_reason: str | None = None
    match: float | None = None  # Jobright's own match score, 0-100
    h1b: bool | None = None  # Jobright's "H1B sponsor likely" label
    salary: str | None = None
    summary: str | None = None
    details: str | None = None  # JSON: responsibilities, skills, must_have, people
    status: RoleStatus = RoleStatus.NEW

    @property
    def key(self) -> str:
        return f"{self.source}:{self.source_job_id}"

    def _check(self) -> None:
        _in_range("score", self.score, 0.0, 1.0)
        _in_range("match", self.match, 0.0, 100.0)


@dataclass(frozen=True, kw_only=True)
class Company(Entity):
    domain: str
    name: str
    linkedin_url: str | None = None
    brief: str | None = None  # two or three lines on what they are hiring for and why it fits
    email_pattern: str | None = None
    pattern_confidence: float | None = None
    pattern_evidence: int = 0
    pattern_source: PatternSource | None = None
    pattern_checked_at: str | None = None
    mx_ok: bool | None = None
    status: CompanyStatus = CompanyStatus.UNKNOWN

    @property
    def key(self) -> str:
        return self.domain

    def _check(self) -> None:
        _in_range("pattern_confidence", self.pattern_confidence, 0.0, 1.0)
        _in_range("pattern_evidence", self.pattern_evidence, 0, 10_000)
        if self.email_pattern is not None:
            literal = _PLACEHOLDER_RE.sub("", self.email_pattern)
            if literal == self.email_pattern or not _LITERAL_RE.match(literal):
                raise ValidationError(
                    f"email_pattern: {self.email_pattern!r} must use {{first}}, {{last}}, {{f}} "
                    "or {l} plus literal [a-z0-9._-] characters"
                )
        if self.status is CompanyStatus.CONFIRMED and not (
            self.email_pattern
            and (
                self.pattern_source is PatternSource.PROVIDER
                or (self.pattern_source is PatternSource.SAMPLES and self.pattern_evidence >= 2)
            )
        ):
            raise ValidationError(
                "status confirmed needs an email_pattern plus pattern_source=provider, "
                "or pattern_source=samples with pattern_evidence >= 2"
            )


@dataclass(frozen=True, kw_only=True)
class Person(Entity):
    linkedin_id: str
    full_name: str
    first: str
    last: str
    company_domain: str
    title: str
    contact_type: ContactType
    linkedin_url: str
    degree: int | None = None
    role_key: str | None = None
    why: str | None = None
    rank: int | None = None  # 1 = message first, within the company
    found_at: str | None = None
    status: PersonStatus = PersonStatus.FOUND

    @property
    def key(self) -> str:
        return self.linkedin_id

    def _check(self) -> None:
        if self.degree is not None and self.degree not in (1, 2, 3):
            raise ValidationError("degree: must be 1, 2 or 3")
        _in_range("rank", self.rank, 1, 1000)


@dataclass(frozen=True, kw_only=True)
class EmailAddress(Entity):
    person_id: str
    address: str
    origin: EmailOrigin
    verified_by: str | None = None
    verified_at: str | None = None
    status: EmailStatus = EmailStatus.CANDIDATE

    @property
    def key(self) -> str:
        return self.person_id

    @property
    def domain(self) -> str:
        return self.address.rsplit("@", 1)[-1]

    def _check(self) -> None:
        object.__setattr__(self, "address", self.address.strip().lower())
        local, _, domain = self.address.partition("@")
        if not local or " " in self.address:
            raise ValidationError(f"address: {self.address!r} is not a valid email address")
        _check_domain("address", domain)


@dataclass(frozen=True, kw_only=True)
class Message(Entity):
    person_id: str
    channel: Channel
    step: int
    body: str
    sender_account: str | None = None
    template_id: str | None = None
    subject: str | None = None
    attachment: str | None = None
    scheduled_at: str | None = None
    sent_at: str | None = None
    gmail_thread_id: str | None = None
    status: MessageStatus = MessageStatus.DRAFT

    LIFECYCLE_FIELDS: ClassVar[frozenset[str]] = frozenset({"status", "sent_at", "gmail_thread_id"})

    @property
    def key(self) -> str:
        return f"{self.person_id}:{self.channel.value}:{self.step}"

    def _check(self) -> None:
        if self.step not in (0, 1, 2):
            raise ValidationError("step: must be 0, 1 or 2")


@dataclass(frozen=True, kw_only=True)
class Run(Entity):
    command: str
    id: int | None = None
    args: str | None = None
    model: str | None = None
    session_id: str | None = None
    started_at: str | None = None
    ended_at: str | None = None
    turns: int | None = None
    cost_usd: float | None = None
    error: str | None = None
    log_path: str | None = None
    status: RunStatus = RunStatus.QUEUED

    @property
    def key(self) -> str:
        return str(self.id)

    def _check(self) -> None:
        if self.turns is not None and self.turns < 0:
            raise ValidationError("turns: must be >= 0")
        if self.cost_usd is not None and self.cost_usd < 0:
            raise ValidationError("cost_usd: must be >= 0")


@dataclass(frozen=True, kw_only=True)
class LookupEntry(Entity):
    provider: Provider
    domain: str
    query: str
    credits: int
    id: int | None = None
    result_summary: str | None = None
    run_id: int | None = None
    at: str | None = None

    @property
    def key(self) -> str:
        return str(self.id)

    def _check(self) -> None:
        if self.credits < 0:
            raise ValidationError("credits: must be >= 0")


# --- dict <-> entity -------------------------------------------------------

E = TypeVar("E", bound=Entity)


def _hints(cls: type[Entity]) -> dict[str, Any]:
    return typing.get_type_hints(cls)


def _coerce(name: str, value: Any, hint: Any) -> Any:
    optional = False
    if typing.get_origin(hint) in (typing.Union, types.UnionType):
        args = [a for a in typing.get_args(hint) if a is not type(None)]
        optional = len(args) < len(typing.get_args(hint))
        (hint,) = args
    if value is None:
        if optional:
            return None
        raise ValidationError(f"{name}: is required")
    if isinstance(hint, type) and issubclass(hint, StrEnum):
        try:
            return hint(value)
        except ValueError:
            allowed = ", ".join(m.value for m in hint)
            raise ValidationError(f"{name}: {value!r} is not one of: {allowed}") from None
    if hint is bool:
        if not isinstance(value, bool):
            raise ValidationError(f"{name}: must be true or false, got {value!r}")
    elif hint is int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValidationError(f"{name}: must be an integer, got {value!r}")
    elif hint is float:
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise ValidationError(f"{name}: must be a number, got {value!r}")
        value = float(value)
    elif hint is str and not isinstance(value, str):
        raise ValidationError(f"{name}: must be a string, got {value!r}")
    return value


def field_names(cls: type[Entity]) -> list[str]:
    return [f.name for f in dataclasses.fields(cls)]


def required_fields(cls: type[Entity]) -> list[str]:
    return [
        f.name
        for f in dataclasses.fields(cls)
        if f.default is dataclasses.MISSING and f.default_factory is dataclasses.MISSING
    ]


def from_dict(cls: type[E], data: dict[str, Any]) -> E:
    """Build and validate an entity from plain data (e.g. an MCP tool argument)."""
    names = set(field_names(cls))
    unknown = sorted(set(data) - names)
    if unknown:
        raise ValidationError(
            f"unknown field(s): {', '.join(unknown)}. Allowed: {', '.join(sorted(names))}"
        )
    missing = [n for n in required_fields(cls) if data.get(n) is None]
    if missing:
        raise ValidationError(f"missing required field(s): {', '.join(missing)}")
    hints = _hints(cls)
    return cls(**{k: _coerce(k, v, hints[k]) for k, v in data.items()})


def to_dict(entity: Entity) -> dict[str, Any]:
    """Plain JSON-safe dict (enums as strings) plus the natural `key`."""
    out: dict[str, Any] = {f.name: getattr(entity, f.name) for f in dataclasses.fields(entity)}
    out = {k: (v.value if isinstance(v, StrEnum) else v) for k, v in out.items()}
    out["key"] = entity.key  # type: ignore[attr-defined]
    return out
