"""Outbox settings: a JSON file the Settings screen edits. Holds no secrets.

Every value Dharmil has not given yet is a placeholder here: no senders, no resume, and a sample
template whose `[[...]]` markers block approval until they are replaced.
"""

from __future__ import annotations

import dataclasses
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from job_outreach.models import ValidationError

PLACEHOLDER_MARK = "[["  # drafts containing this cannot be approved

DEFAULT_EMAIL_SUBJECT = "[[EDIT ME: subject]] {role_title} at {company}"
DEFAULT_EMAIL_BODY = (
    "Hi {first},\n\n"
    "[[EDIT ME: one or two sentences on who you are and why this team: {why}]]\n\n"
    "I applied for {role_title} and would value a quick word. My resume is attached.\n\n"
    "{signature}"
)
DEFAULT_FOLLOWUP_BODY = (
    "Hi {first},\n\n[[EDIT ME: a short, polite nudge that adds something new]]\n\n{signature}"
)
DEFAULT_LINKEDIN_NOTE = "Hi {first}, [[EDIT ME: short note, max 300 characters]]"

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", re.IGNORECASE)
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")


@dataclass(frozen=True, kw_only=True)
class Sender:
    id: str  # also the name of its token file: secrets/gmail/<id>.json
    email: str
    display_name: str = ""
    daily_cap: int = 20  # ceiling once warmed up
    started_on: str | None = None  # ISO date the account began sending; drives the ramp-up

    def __post_init__(self) -> None:
        if not _ID_RE.match(self.id):
            raise ValidationError(f"sender id {self.id!r}: use lowercase letters, digits, - or _")
        if not _EMAIL_RE.match(self.email):
            raise ValidationError(f"sender {self.id}: {self.email!r} is not an email address")
        if not 1 <= self.daily_cap <= 500:
            raise ValidationError(f"sender {self.id}: daily_cap must be between 1 and 500")
        if self.started_on is not None:
            try:
                from datetime import date

                date.fromisoformat(self.started_on)
            except ValueError:
                raise ValidationError(f"sender {self.id}: started_on must be YYYY-MM-DD") from None


@dataclass(frozen=True, kw_only=True)
class Settings:
    senders: tuple[Sender, ...] = ()
    resume_path: str = "data/resume.pdf"  # git-ignored (*.pdf); a placeholder until chosen
    signature: str = "[[EDIT ME: name, phone, links]]"
    email_subject: str = DEFAULT_EMAIL_SUBJECT
    email_body: str = DEFAULT_EMAIL_BODY
    followup_subject: str = "Re: {subject}"
    followup_body: str = DEFAULT_FOLLOWUP_BODY
    linkedin_note: str = DEFAULT_LINKEDIN_NOTE
    followup_days: tuple[int, int] = (4, 7)  # wait after step 0 is sent, then after step 1
    timezone: str = "America/New_York"
    window_start_hour: int = 9
    window_end_hour: int = 17
    weekdays_only: bool = True
    ramp_start: int = 5  # emails/day for a new sender
    ramp_step: int = 5  # added per full week since started_on
    min_gap_seconds: int = 90  # pause between two sends from one sender
    max_per_company_per_day: int = 3
    linkedin_daily_cap: int = 15
    linkedin_weekly_cap: int = 80
    extra: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    def __post_init__(self) -> None:
        ids = [s.id for s in self.senders]
        if len(set(ids)) != len(ids):
            raise ValidationError("senders: ids must be unique")
        if len(self.followup_days) != 2 or any(d < 1 for d in self.followup_days):
            raise ValidationError("followup_days: give two whole numbers of days, each >= 1")
        if not 0 <= self.window_start_hour < self.window_end_hour <= 24:
            raise ValidationError("window: start hour must be before end hour, within 0-24")
        for name in ("ramp_start", "linkedin_daily_cap", "linkedin_weekly_cap"):
            if getattr(self, name) < 1:
                raise ValidationError(f"{name}: must be >= 1")
        for name in ("ramp_step", "min_gap_seconds", "max_per_company_per_day"):
            if getattr(self, name) < 0:
                raise ValidationError(f"{name}: must be >= 0")
        if self.max_per_company_per_day < 1:
            raise ValidationError("max_per_company_per_day: must be >= 1")
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValidationError(f"timezone: {self.timezone!r} is not a known time zone") from None

    def sender(self, sender_id: str) -> Sender:
        for s in self.senders:
            if s.id == sender_id:
                return s
        raise ValidationError(f"sender account {sender_id!r} is not in Settings")


def _from_dict(data: dict[str, Any]) -> Settings:
    allowed = {f.name for f in dataclasses.fields(Settings)} - {"extra"}
    unknown = sorted(set(data) - allowed)
    if unknown:
        raise ValidationError(f"unknown setting(s): {', '.join(unknown)}")
    data = dict(data)
    try:
        if "senders" in data:
            data["senders"] = tuple(Sender(**s) for s in data["senders"])
        if "followup_days" in data:
            data["followup_days"] = tuple(data["followup_days"])
        return Settings(**data)
    except TypeError as exc:
        raise ValidationError(f"settings: {exc}") from None


def from_json(text: str) -> Settings:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValidationError(f"settings are not valid JSON: {exc}") from None
    if not isinstance(data, dict):
        raise ValidationError("settings must be a JSON object")
    return _from_dict(data)


def to_json(settings: Settings) -> str:
    data = dataclasses.asdict(settings)
    data.pop("extra", None)
    return json.dumps(data, indent=2) + "\n"


def load_settings(path: str | Path) -> Settings:
    p = Path(path)
    return from_json(p.read_text()) if p.exists() else Settings()


def save_settings(path: str | Path, settings: Settings) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(to_json(settings))
    os.replace(tmp, p)
