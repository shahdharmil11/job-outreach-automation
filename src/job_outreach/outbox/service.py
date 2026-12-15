"""Outbox use cases: drafts, approval, capped sending, follow-ups, LinkedIn hand-off.

Approval is a human act in the web app. Nothing here approves on its own, and sending only ever
touches messages already in `approved`. Every send is re-checked (window, caps, address, sender).
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from job_outreach.models import (
    Channel,
    Company,
    CompanyStatus,
    EmailAddress,
    EmailStatus,
    Message,
    MessageStatus,
    Person,
    PersonStatus,
    Role,
    ValidationError,
)
from job_outreach.outbox import limits
from job_outreach.outbox.compose import (
    find_placeholders,
    render,
    validate_linkedin_invite,
)
from job_outreach.outbox.gmail import MailClient
from job_outreach.outbox.mime import build_email
from job_outreach.outbox.settings import Settings
from job_outreach.patterns.service import guess_email
from job_outreach.store import Repo

_LINKEDIN = (Channel.LINKEDIN_INVITE, Channel.LINKEDIN_DM)
_OPEN = (MessageStatus.DRAFT, MessageStatus.APPROVED)
_BOUNCE_SENDERS = ("mailer-daemon", "postmaster")


class Deferred(ValidationError):
    """Not an error: a rule says this one waits (window, cap). The message says which."""


class SendJournal:
    """Append-only intent log. A `begin` with no `done`/`cancel` means a send of unknown outcome:
    that message is never re-sent automatically, because a duplicate email cannot be undone."""

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        self._lock = threading.Lock()

    def _write(self, key: str, phase: str, at: str) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock, self._path.open("a") as fh:
            fh.write(json.dumps({"key": key, "phase": phase, "at": at}) + "\n")
            fh.flush()

    def begin(self, key: str, at: str) -> None:
        self._write(key, "begin", at)

    def done(self, key: str, at: str) -> None:
        self._write(key, "done", at)

    def cancel(self, key: str, at: str) -> None:
        self._write(key, "cancel", at)

    def pending(self) -> list[str]:
        state: dict[str, str] = {}
        if self._path.exists():
            for line in self._path.read_text().splitlines():
                row = json.loads(line)
                state[row["key"]] = row["phase"]
        return [k for k, phase in state.items() if phase == "begin"]


@dataclass
class DraftReport:
    created: list[str] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)


@dataclass
class BatchReport:
    sent: list[str] = field(default_factory=list)
    deferred: list[tuple[str, str]] = field(default_factory=list)
    failed: list[tuple[str, str]] = field(default_factory=list)


class OutboxService:
    def __init__(
        self,
        repo: Repo,
        settings: Callable[[], Settings],
        mail: MailClient,
        *,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        journal: SendJournal,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._repo = repo
        self._settings = settings
        self._mail = mail
        self._now = now
        self._journal = journal
        self._sleep = sleep
        self._send_lock = threading.Lock()

    # --- helpers -----------------------------------------------------------------------------

    def _ts(self) -> str:
        return self._now().isoformat()

    def _message(self, key: str) -> Message:
        msg = self._repo.get(Message, key)
        if msg is None:
            raise ValidationError(f"message {key} does not exist")
        return msg

    def _all(self, **filters) -> list[Message]:
        return self._repo.list(Message, **filters)

    def _context(self, person: Person, settings: Settings, sender_name: str = "") -> dict[str, str]:
        company = self._repo.get(Company, person.company_domain)
        role = self._repo.get(Role, person.role_key) if person.role_key else None
        return {
            "note": self._note(person),
            "first": person.first,
            "last": person.last,
            "full_name": person.full_name,
            "company": company.name if company else person.company_domain,
            "role_title": role.title if role else "an engineering role",
            "why": person.why or "your team's work",
            "signature": settings.signature,
            "sender_name": sender_name,
        }

    def _note(self, person: Person) -> str:
        """What research wrote for this person and role, without the greeting and the sign-off."""
        msg = self._repo.get(Message, f"{person.linkedin_id}:{Channel.LINKEDIN_INVITE.value}:0")
        if msg is None or msg.template_id != "research":
            return "[[EDIT ME: why you are writing to this person about this role]]"
        text = re.sub(r"^\s*(hi|hey|hello)\b[^,\n]*,\s*", "", msg.body, flags=re.I)
        text = re.sub(r"\s*\bDharmil\s*$", "", text).strip()
        return text[:1].upper() + text[1:]

    def _address(self, person: Person) -> EmailAddress | None:
        """The address on file, or one derived from the company's confirmed pattern."""
        address = self._repo.get(EmailAddress, person.linkedin_id)
        company = self._repo.get(Company, person.company_domain)
        if address or company is None or company.status is not CompanyStatus.CONFIRMED:
            return address
        try:
            guess = guess_email(self._repo, company.domain, person.first, person.last)
            return self._repo.upsert(
                EmailAddress,
                {"person_id": person.linkedin_id, "address": guess, "origin": "derived"},
            )
        except ValueError:  # no pattern, or a name the pattern cannot use
            return None

    # --- drafting ----------------------------------------------------------------------------

    def create_drafts(self, domain: str | None = None) -> DraftReport:
        """Step-0 drafts for every approved contact that has none yet. Idempotent."""
        settings = self._settings()
        report = DraftReport()
        for person in self._repo.list(Person, status=PersonStatus.APPROVED):
            if domain and person.company_domain != domain.lower():
                continue
            self._draft_email(person, settings, report)
            self._draft_linkedin(person, settings, report)
        return report

    def _draft_email(self, person: Person, settings: Settings, report: DraftReport) -> None:
        key = f"{person.linkedin_id}:email:0"
        if self._repo.get(Message, key) is not None:
            return
        address = self._address(person)
        if address is None or address.status is EmailStatus.BOUNCED:
            report.skipped.append((person.linkedin_id, "no email address on file"))
            return
        sender = limits.pick_sender(settings, self._all(channel=Channel.EMAIL), self._now())
        ctx = self._context(person, settings, sender.display_name)
        msg = self._repo.upsert(
            Message,
            {
                "person_id": person.linkedin_id,
                "channel": Channel.EMAIL,
                "step": 0,
                "sender_account": sender.id,
                "template_id": "default",
                "subject": render(settings.email_subject, ctx),
                "body": render(settings.email_body, ctx),
            },
        )
        report.created.append(msg.key)

    def _draft_linkedin(self, person: Person, settings: Settings, report: DraftReport) -> None:
        channel = Channel.LINKEDIN_DM if person.degree == 1 else Channel.LINKEDIN_INVITE
        if self._repo.get(Message, f"{person.linkedin_id}:{channel.value}:0") is not None:
            return
        body = render(settings.linkedin_note, self._context(person, settings))
        msg = self._repo.upsert(
            Message,
            {
                "person_id": person.linkedin_id,
                "channel": channel,
                "step": 0,
                "template_id": "default",
                "body": body,
            },
        )
        report.created.append(msg.key)

    def create_followups(self) -> DraftReport:
        """Step 1 / 2 email drafts once the wait has passed. Same sender, no reply on file."""
        settings = self._settings()
        report = DraftReport()
        now = self._now()
        by_person: dict[str, list[Message]] = {}
        for m in self._all(channel=Channel.EMAIL):
            by_person.setdefault(m.person_id, []).append(m)
        for person_id, items in by_person.items():
            items.sort(key=lambda m: m.step)
            last = items[-1]
            if last.status is not MessageStatus.SENT or last.step >= 2:
                continue
            if any(m.status in (MessageStatus.REPLIED, MessageStatus.BOUNCED) for m in items):
                continue
            first = items[0]
            if not first.gmail_thread_id or not last.sent_at:
                continue
            sent_at = datetime.fromisoformat(last.sent_at)
            step = last.step + 1
            if not limits.followup_due(sent_at, step, settings, now):
                continue
            person = self._repo.get(Person, person_id)
            ctx = {**self._context(person, settings), "subject": first.subject or ""}
            msg = self._repo.upsert(
                Message,
                {
                    "person_id": person_id,
                    "channel": Channel.EMAIL,
                    "step": step,
                    "sender_account": first.sender_account,
                    "template_id": "followup",
                    "subject": render(settings.followup_subject, ctx),
                    "body": render(settings.followup_body, ctx),
                },
            )
            report.created.append(msg.key)
        return report

    @staticmethod
    def version(msg: Message) -> str:
        """Fingerprint of everything an approval covers. The Approve button carries the one the
        human saw, so a background edit between viewing and clicking cannot be approved unseen."""
        parts = (msg.subject, msg.body, msg.attachment, msg.sender_account)
        return hashlib.sha256(json.dumps(parts).encode()).hexdigest()[:16]

    @staticmethod
    def _attachment(msg: Message, settings: Settings) -> Path | None:
        """The PDF to attach. A custom one must live in the same folder as the resume setting."""
        if msg.attachment is None:
            return Path(settings.resume_path) if msg.step == 0 else None
        folder = Path(settings.resume_path).resolve().parent
        path = Path(msg.attachment).resolve()
        if not path.is_relative_to(folder):
            raise ValidationError(
                f"{msg.key}: attachment {msg.attachment} is outside the resume folder {folder}"
            )
        return path

    # --- editing and approval (human actions) ------------------------------------------------

    def edit(self, key: str, *, subject: str | None = None, body: str | None = None) -> Message:
        msg = self._message(key)
        data: dict = {"person_id": msg.person_id, "channel": msg.channel, "step": msg.step}
        if msg.channel is Channel.EMAIL and subject is not None:
            data["subject"] = subject
        if body is not None:
            data["body"] = body
        return self._repo.upsert(Message, data)

    def approve(self, key: str, *, version: str | None = None) -> Message:
        settings = self._settings()
        msg = self._message(key)
        if version is not None and version != self.version(msg):
            raise ValidationError(f"{key}: it changed since you opened this page; review it again")
        for label, text in (("subject", msg.subject or ""), ("body", msg.body)):
            found = find_placeholders(text)
            if found:
                raise ValidationError(f"{key}: the {label} still has {found[0]}; replace it first")
        if msg.channel is Channel.LINKEDIN_INVITE:
            validate_linkedin_invite(msg.body)
        if msg.channel is Channel.EMAIL:
            settings.sender(msg.sender_account or "")
            resume = self._attachment(msg, settings)
            if resume is not None and not resume.is_file():
                raise ValidationError(f"{key}: resume not found at {resume}; set it in Settings")
        return self._repo.transition_message(key, MessageStatus.APPROVED)

    def unapprove(self, key: str) -> Message:
        return self._repo.transition_message(key, MessageStatus.DRAFT)

    def stop(self, key: str) -> Message:
        return self._repo.transition_message(key, MessageStatus.STOPPED)

    def mark_replied(self, key: str) -> Message:
        return self._repo.transition_message(key, MessageStatus.REPLIED)

    def mark_bounced(self, key: str) -> Message:
        msg = self._repo.transition_message(key, MessageStatus.BOUNCED)
        self._bounce_address(msg.person_id)
        return msg

    def _bounce_address(self, person_id: str) -> None:
        address = self._repo.get(EmailAddress, person_id)
        if address is not None:
            self._repo.upsert(
                EmailAddress,
                {"person_id": person_id, "address": address.address, "status": EmailStatus.BOUNCED},
            )

    # --- sending email -----------------------------------------------------------------------

    def unfinished_sends(self) -> list[str]:
        return self._journal.pending()

    def resolve_unfinished(self, key: str, *, was_sent: bool, thread_id: str | None = None) -> str:
        """After checking Gmail's Sent folder by hand: record what actually happened."""
        if key not in self._journal.pending():
            raise ValidationError(f"{key} has no unfinished send")
        note = "Recorded"
        if was_sent:
            msg = self._message(key)
            if msg.status is MessageStatus.APPROVED:
                self._repo.transition_message(
                    key, MessageStatus.SENT, gmail_thread_id=thread_id, record_only=True
                )
                if not thread_id and msg.step == 0:
                    note = (
                        "Recorded as sent; with no Gmail thread id, no follow-ups will be drafted"
                    )
            elif msg.status is not MessageStatus.SENT:
                note = (
                    f"Cleared, but the row is {msg.status.value} so it is not recorded as sent; "
                    "fix it by hand"
                )
            self._journal.done(key, self._ts())
        else:
            self._journal.cancel(key, self._ts())
        return note

    def _precheck(self, msg: Message, settings: Settings) -> None:
        now = self._now()
        if msg.channel is not Channel.EMAIL:
            raise ValidationError(f"{msg.key}: not an email")
        if msg.status is not MessageStatus.APPROVED:
            raise ValidationError(
                f"{msg.key}: only approved messages are sent (it is {msg.status})"
            )
        if msg.key in self._journal.pending():
            raise ValidationError(
                f"{msg.key}: an earlier send attempt has an unknown outcome. "
                "Check Gmail's Sent folder, then resolve it on the Outbox screen"
            )
        if not limits.in_window(now, settings):
            raise Deferred(
                f"{msg.key}: outside the send window "
                f"({settings.window_start_hour}:00-{settings.window_end_hour}:00 "
                f"{settings.timezone})"
            )
        sender = settings.sender(msg.sender_account or "")
        all_email = self._all(channel=Channel.EMAIL)
        if limits.email_capacity(sender, all_email, now, settings) <= 0:
            raise Deferred(
                f"{msg.key}: sender {sender.id} reached today's cap of "
                f"{limits.effective_cap(sender, settings, now)}"
            )
        domain = self._repo.get(Person, msg.person_id).company_domain
        same_company = [
            m
            for m in all_email
            if (p := self._repo.get(Person, m.person_id)) and p.company_domain == domain
        ]
        if limits.sent_today(same_company, now, settings) >= settings.max_per_company_per_day:
            raise Deferred(
                f"{msg.key}: company {domain} already got "
                f"{settings.max_per_company_per_day} emails today"
            )
        self._repo.ensure_sendable(msg.key)

    def _check_thread(self, msg: Message, settings: Settings) -> list:
        """For a follow-up: stop if the person replied or the address bounced; else the thread."""
        first = self._message(f"{msg.person_id}:email:0")
        if not first.gmail_thread_id:
            raise ValidationError(f"{msg.key}: step 0 has no Gmail thread to reply in")
        sender = settings.sender(msg.sender_account or "")
        thread = self._mail.thread_messages(sender.id, first.gmail_thread_id)
        outsiders = [t for t in thread if t.from_address != sender.email.lower()]
        if not outsiders:
            return thread
        sent = [
            m
            for m in self._all(person_id=msg.person_id, channel=Channel.EMAIL)
            if m.status is MessageStatus.SENT
        ]
        latest = max(sent, key=lambda m: m.step) if sent else None
        bounced = any(t.from_address.startswith(_BOUNCE_SENDERS) for t in outsiders)
        if latest is not None:
            if bounced:
                self.mark_bounced(latest.key)
            else:
                self.mark_replied(latest.key)
        self._repo.transition_message(msg.key, MessageStatus.STOPPED)
        raise ValidationError(
            f"{msg.key}: the contact {'bounced' if bounced else 'replied'}; follow-up stopped"
        )

    def send_email(self, key: str) -> Message:
        with self._exclusive():
            return self._send(key)

    @contextlib.contextmanager
    def _exclusive(self):
        if not self._send_lock.acquire(blocking=False):
            raise ValidationError("another send is already running; wait for it to finish")
        try:
            yield
        finally:
            self._send_lock.release()

    def _send(self, key: str) -> Message:
        settings = self._settings()
        msg = self._message(key)
        self._precheck(msg, settings)
        sender = settings.sender(msg.sender_account or "")
        address = self._repo.get(EmailAddress, msg.person_id)
        thread_id = in_reply_to = None
        references: list[str] = []
        if msg.step > 0:
            thread = self._check_thread(msg, settings)
            first = self._message(f"{msg.person_id}:email:0")
            thread_id = first.gmail_thread_id
            references = [t.rfc_message_id for t in thread if t.rfc_message_id]
            in_reply_to = references[-1] if references else None
        resume = self._attachment(msg, settings)
        raw = build_email(
            sender=f"{sender.display_name} <{sender.email}>"
            if sender.display_name
            else sender.email,
            to=address.address,
            subject=msg.subject or "",
            body=msg.body,
            pdf=resume,
            in_reply_to=in_reply_to,
            references=references,
        )
        self._journal.begin(key, self._ts())
        try:
            sent = self._mail.send(sender.id, raw, thread_id)
        except RuntimeError:
            self._journal.cancel(key, self._ts())  # the API refused it: definitely not sent
            raise
        except Exception as exc:
            raise ValidationError(
                f"{key}: the send outcome is unknown ({exc}). Check Gmail's Sent folder, then "
                "resolve it on the Outbox screen. It will not be re-sent automatically"
            ) from exc
        updated = self._repo.transition_message(
            key, MessageStatus.SENT, gmail_thread_id=thread_id or sent.thread_id
        )
        self._journal.done(key, self._ts())
        return updated

    def send_batch(self, limit: int | None = None) -> BatchReport:
        """Send approved emails, oldest first, pausing `min_gap_seconds` between one sender's."""
        report = BatchReport()
        with self._exclusive():
            settings = self._settings()
            last_by_sender: dict[str, float] = {}
            queue = [m for m in self._all(channel=Channel.EMAIL, status=MessageStatus.APPROVED)]
            for msg in sorted(queue, key=lambda m: (m.step, m.person_id)):
                if limit is not None and len(report.sent) >= limit:
                    break
                gap = settings.min_gap_seconds
                prev = last_by_sender.get(msg.sender_account or "")
                if prev is not None and gap:
                    wait = gap - (time.monotonic() - prev)
                    if wait > 0:
                        self._sleep(wait)
                try:
                    self._send(msg.key)
                except Deferred as exc:
                    report.deferred.append((msg.key, str(exc)))
                    if "window" in str(exc):
                        break
                except Exception as exc:  # one bad row must not stop the others
                    report.failed.append((msg.key, str(exc)))
                else:
                    report.sent.append(msg.key)
                    last_by_sender[msg.sender_account or ""] = time.monotonic()
        return report

    def snapshot(self) -> dict:
        """Numbers for the Outbox header: is sending open, and what is left per sender today."""
        settings, now = self._settings(), self._now()
        email = self._all(channel=Channel.EMAIL)
        return {
            "window_open": limits.in_window(now, settings),
            "window": f"{settings.window_start_hour}:00-{settings.window_end_hour}:00 "
            f"{settings.timezone}" + (", weekdays" if settings.weekdays_only else ""),
            "senders": [
                {
                    "id": s.id,
                    "email": s.email,
                    "sent_today": limits.sent_today(email, now, settings, sender=s.id),
                    "cap": limits.effective_cap(s, settings, now),
                }
                for s in settings.senders
            ],
            "linkedin_remaining": self.linkedin_remaining(),
            "unfinished": self.unfinished_sends(),
        }

    # --- LinkedIn (Dharmil sends by hand; nothing in the app starts /send) -------------------

    def sent_by_hand(self, key: str, body: str | None = None) -> Message:
        """Dharmil says he sent this note himself: save his wording, approve it and record it."""
        msg = self._message(key)
        if msg.channel not in _LINKEDIN:
            raise ValidationError(f"{key}: not a LinkedIn message")
        if msg.status not in _OPEN:
            raise ValidationError(f"{key}: already {msg.status.value}")
        if body and body.strip() != msg.body:
            msg = self.edit(key, body=body.strip())
        if msg.status is MessageStatus.DRAFT:
            self.approve(key)
        return self.mark_linkedin_sent(key)

    def linkedin_batch(self) -> list[Message]:
        """Approved LinkedIn rows, capped by what is left today and this week."""
        settings, now = self._settings(), self._now()
        if not limits.in_window(now, settings):
            return []
        every = [m for m in self._all() if m.channel in _LINKEDIN]
        room = limits.linkedin_capacity(every, now, settings)
        approved = [m for m in every if m.status is MessageStatus.APPROVED]
        return sorted(approved, key=lambda m: (m.step, m.person_id))[:room]

    def linkedin_remaining(self) -> int:
        every = [m for m in self._all() if m.channel in _LINKEDIN]
        return limits.linkedin_capacity(every, self._now(), self._settings())

    def linkedin_queue(self) -> dict:
        """What Claude in Chrome may send now: exact text, target profile, caps left."""
        rows = []
        for m in self.linkedin_batch():
            person = self._repo.get(Person, m.person_id)
            rows.append(
                {
                    "key": m.key,
                    "kind": "invite" if m.channel is Channel.LINKEDIN_INVITE else "dm",
                    "full_name": person.full_name,
                    "linkedin_url": person.linkedin_url,
                    "text": m.body,
                }
            )
        return {"items": rows, "remaining_today": self.linkedin_remaining()}

    def mark_linkedin_sent(self, key: str) -> Message:
        """Record a LinkedIn message that was just sent. This is a record of a fact, so it checks
        approval only; the window and caps gate what `linkedin_queue` offers. Refusing here would
        leave a sent message approved and get it offered, and sent, again."""
        msg = self._message(key)
        if msg.channel not in _LINKEDIN:
            raise ValidationError(f"{key}: not a LinkedIn message")
        if msg.status is not MessageStatus.APPROVED:
            raise ValidationError(f"{key}: only approved messages are sent (it is {msg.status})")
        return self._repo.transition_message(key, MessageStatus.SENT)
