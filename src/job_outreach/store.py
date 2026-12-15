"""SQLite repository. All writes go through here, so every rule is enforced in one place.

Upserts merge: fields that are omitted (None) or empty ("") never overwrite stored values.
Message lifecycle (status, sent_at, gmail_thread_id) changes only via `transition_message`.
"""

from __future__ import annotations

import contextlib
import dataclasses
import sqlite3
import threading
import types
import typing
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any, TypeVar

from job_outreach.models import (
    Channel,
    Company,
    CompanyStatus,
    EmailAddress,
    EmailStatus,
    Entity,
    LookupEntry,
    Message,
    MessageStatus,
    Person,
    Role,
    Run,
    RunStatus,
    ValidationError,
    field_names,
    from_dict,
)

E = TypeVar("E", bound=Entity)


class IllegalTransition(ValueError):
    """A state change the rules forbid. The message is shown to Claude."""


_TABLES: dict[type[Entity], str] = {
    Role: "roles",
    Company: "companies",
    Person: "people",
    EmailAddress: "email_addresses",
    Message: "messages",
    Run: "runs",
    LookupEntry: "lookup_ledger",
}
_KEY_FORMAT: dict[type[Entity], str] = {
    Role: "{source}:{source_job_id}",
    Company: "{domain}",
    Person: "{linkedin_id}",
    EmailAddress: "{person_id}",
    Message: "{person_id}:{channel}:{step}",
}
_AUTO_ID = (Run, LookupEntry)

_MESSAGE_MOVES: dict[MessageStatus, set[MessageStatus]] = {
    MessageStatus.DRAFT: {MessageStatus.APPROVED, MessageStatus.STOPPED},
    MessageStatus.APPROVED: {MessageStatus.DRAFT, MessageStatus.SENT, MessageStatus.STOPPED},
    MessageStatus.SENT: {MessageStatus.REPLIED, MessageStatus.BOUNCED, MessageStatus.STOPPED},
    MessageStatus.REPLIED: set(),
    MessageStatus.BOUNCED: set(),
    MessageStatus.STOPPED: set(),
}
_MESSAGE_FROZEN = {
    MessageStatus.SENT,
    MessageStatus.REPLIED,
    MessageStatus.BOUNCED,
    MessageStatus.STOPPED,
}
_RUN_MOVES: dict[RunStatus, set[RunStatus]] = {
    RunStatus.QUEUED: {RunStatus.RUNNING, RunStatus.FAILED, RunStatus.STOPPED},
    RunStatus.RUNNING: {RunStatus.RUNNING, RunStatus.DONE, RunStatus.FAILED, RunStatus.STOPPED},
    RunStatus.DONE: set(),
    RunStatus.FAILED: set(),
    RunStatus.STOPPED: set(),
}
_RUN_TERMINAL = {RunStatus.DONE, RunStatus.FAILED, RunStatus.STOPPED}
_EMAIL_FACTS = {"status", "verified_by", "verified_at"}
_PATTERN_FACTS = {"status", "pattern_evidence", "pattern_source"}
_RUN_IMMUTABLE = {"id", "command", "started_at"}


def _sql_type(hint: Any) -> str:
    if typing.get_origin(hint) in (typing.Union, types.UnionType):
        hint = next(a for a in typing.get_args(hint) if a is not type(None))
    if hint in (bool, int):
        return "INTEGER"
    if hint is float:
        return "REAL"
    return "TEXT"


def _create_sql() -> list[str]:
    stmts = []
    for cls, table in _TABLES.items():
        hints = typing.get_type_hints(cls)
        cols = [
            f"{name} {_sql_type(hints[name])}"
            for name in field_names(cls)
            if not (cls in _AUTO_ID and name == "id")
        ]
        head = "id INTEGER PRIMARY KEY AUTOINCREMENT" if cls in _AUTO_ID else "key TEXT PRIMARY KEY"
        stmts.append(f"CREATE TABLE {table} ({head}, {', '.join(cols)})")
    stmts += [
        "CREATE INDEX idx_people_company ON people(company_domain)",
        "CREATE INDEX idx_messages_person ON messages(person_id)",
        "CREATE INDEX idx_ledger_domain ON lookup_ledger(domain)",
        "CREATE TRIGGER ledger_no_update BEFORE UPDATE ON lookup_ledger "
        "BEGIN SELECT RAISE(ABORT, 'lookup_ledger is append-only'); END",
        "CREATE TRIGGER ledger_no_delete BEFORE DELETE ON lookup_ledger "
        "BEGIN SELECT RAISE(ABORT, 'lookup_ledger is append-only'); END",
    ]
    return stmts


def _add_missing_columns(db: sqlite3.Connection) -> None:
    """Bring tables made by an older version up to the current model (new databases have all)."""
    for cls, table in _TABLES.items():
        have = {row[1] for row in db.execute(f"PRAGMA table_info({table})")}
        hints = typing.get_type_hints(cls)
        for name in field_names(cls):
            if name not in have:
                db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {_sql_type(hints[name])}")


# Append new migrations; never edit old ones. Index + 1 == PRAGMA user_version after applying.
_MIGRATIONS: list[Callable[[sqlite3.Connection], None]] = [
    lambda db: [db.execute(s) for s in _create_sql()] and None,
    _add_missing_columns,  # match/h1b/salary/summary/details, brief, rank
]


def _to_db(value: Any) -> Any:
    if isinstance(value, StrEnum):
        return value.value
    if isinstance(value, bool):
        return int(value)
    return value


class Repo:
    def __init__(self, db: sqlite3.Connection, now: Callable[[], datetime]) -> None:
        self._db = db
        self._now = now
        self._lock = threading.RLock()
        self._depth = 0

    @classmethod
    def open(
        cls,
        path: str | Path = ":memory:",
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> Repo:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout = 5000")
        if str(path) != ":memory:":
            db.execute("PRAGMA journal_mode = WAL")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        for i, migrate in enumerate(_MIGRATIONS[version:], start=version + 1):
            db.execute("BEGIN IMMEDIATE")
            if db.execute("PRAGMA user_version").fetchone()[0] >= i:
                db.execute("ROLLBACK")
                continue
            try:
                migrate(db)
                db.execute(f"PRAGMA user_version = {i}")
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                db.close()
                raise
        return cls(db, now)

    @contextlib.contextmanager
    def _tx(self) -> Iterator[None]:
        """Serialise read-modify-write across threads and processes (BEGIN IMMEDIATE)."""
        with self._lock:
            if self._depth:
                yield
                return
            self._db.execute("BEGIN IMMEDIATE")
            self._depth = 1
            try:
                yield
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            else:
                try:
                    self._db.execute("COMMIT")
                except BaseException:
                    self._db.execute("ROLLBACK")
                    raise
            finally:
                self._depth = 0

    def close(self) -> None:
        self._db.close()

    def _ts(self) -> str:
        return self._now().isoformat()

    # --- reads -------------------------------------------------------------

    def _entity(self, cls: type[E], row: sqlite3.Row) -> E:
        hints = typing.get_type_hints(cls)
        data = {}
        for name in field_names(cls):
            value = row[name]
            if (
                value is not None
                and _sql_type(hints[name]) == "INTEGER"
                and "bool" in str(hints[name])
            ):
                value = bool(value)
            data[name] = value
        return from_dict(cls, data)

    def get(self, cls: type[E], key: str | int) -> E | None:
        col = "id" if cls in _AUTO_ID else "key"
        row = self._db.execute(f"SELECT * FROM {_TABLES[cls]} WHERE {col} = ?", (key,)).fetchone()
        return self._entity(cls, row) if row else None

    def list(self, cls: type[E], **filters: Any) -> list[E]:
        unknown = sorted(set(filters) - set(field_names(cls)))
        if unknown:
            raise ValidationError(
                f"unknown filter(s): {', '.join(unknown)}. Allowed: {', '.join(field_names(cls))}"
            )
        active = {k: _to_db(v) for k, v in filters.items() if v is not None}
        where = " AND ".join(f"{k} = ?" for k in active) or "1"
        rows = self._db.execute(
            f"SELECT * FROM {_TABLES[cls]} WHERE {where} ORDER BY rowid", tuple(active.values())
        ).fetchall()
        return [self._entity(cls, r) for r in rows]

    # --- writes ------------------------------------------------------------

    def _save(self, entity: Entity) -> None:
        cls = type(entity)
        cols = [n for n in field_names(cls) if not (cls in _AUTO_ID and n == "id")]
        values = [_to_db(getattr(entity, n)) for n in cols]
        if cls not in _AUTO_ID:
            cols.insert(0, "key")
            values.insert(0, entity.key)  # type: ignore[attr-defined]
        marks = ", ".join("?" * len(cols))
        table = _TABLES[cls]
        if cls in _AUTO_ID:
            self._db.execute(f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({marks})", values)
            return
        sets = ", ".join(f"{c} = excluded.{c}" for c in cols if c != "key")
        self._db.execute(
            f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({marks}) "
            f"ON CONFLICT(key) DO UPDATE SET {sets}",
            values,
        )

    def _key_for(self, cls: type[Entity], data: dict[str, Any]) -> str:
        fmt = _KEY_FORMAT[cls]
        names = [n for n in field_names(cls) if "{" + n + "}" in fmt]
        missing = [n for n in names if data.get(n) is None]
        if missing:
            raise ValidationError(f"missing required field(s): {', '.join(missing)}")
        vals = {
            n: (v.value if isinstance(v, StrEnum) else v)
            for n in names
            if (v := data[n]) is not None
        }
        if cls is Company:
            vals["domain"] = str(vals["domain"]).strip().lower()
        return fmt.format(**vals)

    def upsert(self, cls: type[E], data: dict[str, Any]) -> E:
        if cls in _AUTO_ID:
            raise ValidationError(f"{cls.__name__} rows are created with their own tools")
        if cls is Message:
            bad = sorted(Message.LIFECYCLE_FIELDS & set(data))
            if bad:
                raise ValidationError(
                    f"{', '.join(bad)}: cannot be set by upsert; use transition_message"
                )
        with self._tx():
            key = self._key_for(cls, data)
            existing = self.get(cls, key)
            merged = dataclasses.asdict(existing) if existing else {}
            merged.update({k: v for k, v in data.items() if v is not None and v != ""})
            if cls in (Role, Person) and not merged.get("found_at"):
                merged["found_at"] = self._ts()
            given = {k: v for k, v in data.items() if v is not None and v != ""}
            if existing and cls is EmailAddress and "address" in given:
                if given["address"].strip().lower() != existing.address:
                    merged.update(status=EmailStatus.CANDIDATE, verified_by=None, verified_at=None)
                    merged.update({k: v for k, v in given.items() if k in _EMAIL_FACTS})
            if existing and cls is Company and "email_pattern" in given:
                if given["email_pattern"] != existing.email_pattern:
                    merged.update(
                        status=CompanyStatus.GUESSED, pattern_evidence=0, pattern_source=None
                    )
                    merged.update({k: v for k, v in given.items() if k in _PATTERN_FACTS})
            if cls is Message:
                merged = self._prepare_message(existing, merged)
            entity = from_dict(cls, merged)
            self._check_refs(entity)
            if existing == entity:
                return existing
            self._save(entity)
            return entity

    def _check_refs(self, entity: Entity) -> None:
        if isinstance(entity, Person):
            if self.get(Company, entity.company_domain) is None:
                raise ValidationError(
                    f"company {entity.company_domain} does not exist; upsert the company first"
                )
        elif isinstance(entity, EmailAddress | Message):
            person = self.get(Person, entity.person_id)
            if person is None:
                raise ValidationError(f"person {entity.person_id} does not exist; upsert it first")
            if isinstance(entity, EmailAddress) and entity.domain != person.company_domain:
                raise ValidationError(
                    f"address domain {entity.domain} does not match the person's company domain "
                    f"{person.company_domain}"
                )

    def _prepare_message(self, existing: Message | None, merged: dict[str, Any]) -> dict[str, Any]:
        if existing and existing.status in _MESSAGE_FROZEN:
            raise ValidationError(
                f"message {existing.key} is {existing.status.value}; it can no longer be edited"
            )
        step = merged.get("step")
        if merged["channel"] in (Channel.EMAIL, "email") and isinstance(step, int):
            if step > 0:
                first = self.get(Message, f"{merged['person_id']}:email:0")
                if first is None:
                    raise ValidationError(
                        "a follow-up needs a step 0 email for the same person first"
                    )
                if not first.sender_account:
                    raise ValidationError(
                        "the step 0 email needs a sender_account before follow-ups"
                    )
                if merged.get("sender_account") in (None, first.sender_account):
                    merged["sender_account"] = first.sender_account
                else:
                    raise ValidationError(
                        f"sender_account: follow-ups must come from {first.sender_account!r}, "
                        "the account that sent step 0"
                    )
            elif existing and merged.get("sender_account") != existing.sender_account:
                follow = self.list(Message, person_id=merged["person_id"], channel="email")
                if any(m.step > 0 for m in follow):
                    raise ValidationError(
                        "sender_account: cannot change step 0's sender once follow-ups exist"
                    )
        if existing:
            body = {k: v for k, v in merged.items() if k not in Message.LIFECYCLE_FIELDS}
            before = {k: v for k, v in dataclasses.asdict(existing).items() if k in body}
            if body != before:
                merged["status"] = MessageStatus.DRAFT  # edited after approval: needs re-approval
        return merged

    def transition_message(
        self,
        key: str,
        to: MessageStatus | str,
        *,
        gmail_thread_id: str | None = None,
        record_only: bool = False,
    ) -> Message:
        """`record_only` skips the send-time email checks when recording a send that already
        happened (nothing is sent by this call)."""
        try:
            to = MessageStatus(to)
        except ValueError:
            allowed = ", ".join(m.value for m in MessageStatus)
            raise ValidationError(f"to_status: {to!r} is not one of: {allowed}") from None
        with self._tx():
            msg = self.get(Message, key)
            if msg is None:
                raise ValidationError(f"message {key} does not exist")
            if to not in _MESSAGE_MOVES[msg.status]:
                raise IllegalTransition(
                    f"illegal transition {msg.status.value} -> {to.value} for {key}"
                )
            if gmail_thread_id and to is not MessageStatus.SENT:
                raise ValidationError("gmail_thread_id can only be set when marking sent")
            if (
                to in (MessageStatus.APPROVED, MessageStatus.SENT)
                and msg.channel is Channel.EMAIL
                and not (record_only and to is MessageStatus.SENT)
            ):
                self._check_email_sendable(msg)
            changes: dict[str, Any] = {"status": to}
            if to is MessageStatus.SENT:
                changes["sent_at"] = self._ts()
                changes["gmail_thread_id"] = gmail_thread_id
            updated = dataclasses.replace(msg, **changes)
            cur = self._db.execute(
                "UPDATE messages SET status = ?, sent_at = ?, gmail_thread_id = ? "
                "WHERE key = ? AND status = ?",
                (to.value, updated.sent_at, updated.gmail_thread_id, key, msg.status.value),
            )
            if cur.rowcount != 1:  # lost a race: someone else moved it first
                raise IllegalTransition(f"{key} changed state concurrently; reload and retry")
            return updated

    def ensure_sendable(self, key: str) -> Message:
        """Run the send-time email checks without changing anything (preflight before Gmail)."""
        msg = self.get(Message, key)
        if msg is None:
            raise ValidationError(f"message {key} does not exist")
        if msg.channel is Channel.EMAIL:
            self._check_email_sendable(msg)
        return msg

    def _check_email_sendable(self, msg: Message) -> None:
        address = self.get(EmailAddress, msg.person_id)
        if address is None:
            raise IllegalTransition(f"{msg.key}: person has no email address on file")
        if address.status is EmailStatus.BOUNCED:
            raise IllegalTransition(f"{msg.key}: the address {address.address} has bounced")
        if not msg.subject:
            raise IllegalTransition(f"{msg.key}: an email needs a subject before approval")
        person = self.get(Person, msg.person_id)
        if person is None or address.domain != person.company_domain:
            raise IllegalTransition(
                f"{msg.key}: the address domain does not match the person's company"
            )
        company = self.get(Company, address.domain)
        # an address a provider verified stands on its own; a derived one needs a confirmed pattern
        verified = address.status is EmailStatus.VERIFIED
        if company is None or not (verified or company.status is CompanyStatus.CONFIRMED):
            raise IllegalTransition(
                f"{msg.key}: the company email pattern is not confirmed, so email is not sendable"
            )
        if company.mx_ok is not True:
            raise IllegalTransition(f"{msg.key}: {company.domain} has no verified mail server")
        if not msg.sender_account:
            raise IllegalTransition(f"{msg.key}: an email needs a sender_account before sending")
        if msg.step > 0:
            first = self.get(Message, f"{msg.person_id}:email:0")
            if first is None or first.sender_account != msg.sender_account:
                raise IllegalTransition(
                    f"{msg.key}: follow-ups must use the sender account of step 0"
                )

    # --- runs and lookup ledger ---------------------------------------------

    def create_run(self, data: dict[str, Any]) -> Run:
        if "id" in data:
            raise ValidationError("id: assigned automatically")
        run = from_dict(Run, {**data, "started_at": self._ts()})
        if run.status is not RunStatus.QUEUED:
            raise ValidationError("status: a new run starts as queued")
        with self._tx():
            self._save(run)
            return self._get_run(self._db.execute("SELECT last_insert_rowid()").fetchone()[0])

    def _get_run(self, run_id: int) -> Run:
        run = self.get(Run, run_id)
        if run is None:
            raise ValidationError(f"run {run_id} does not exist")
        return run

    def update_run(self, run_id: int, data: dict[str, Any]) -> Run:
        bad = sorted(_RUN_IMMUTABLE & set(data))
        if bad:
            raise ValidationError(f"{', '.join(bad)}: cannot be changed on an existing run")
        with self._tx():
            run = self._get_run(run_id)
            merged = {
                **dataclasses.asdict(run),
                **{k: v for k, v in data.items() if v is not None},
            }
            new = from_dict(Run, merged)
            if new.status is not run.status or run.status in _RUN_TERMINAL:
                if new.status not in _RUN_MOVES[run.status]:
                    raise IllegalTransition(
                        f"illegal run transition {run.status.value} -> {new.status.value}"
                    )
            if new.status in _RUN_TERMINAL and new.status is not run.status:
                new = dataclasses.replace(new, ended_at=self._ts())
            cols = [n for n in field_names(Run) if n != "id"]
            sets = ", ".join(f"{c} = ?" for c in cols)
            cur = self._db.execute(
                f"UPDATE runs SET {sets} WHERE id = ? AND status = ?",
                [*(_to_db(getattr(new, c)) for c in cols), run_id, run.status.value],
            )
            if cur.rowcount != 1:
                raise IllegalTransition(f"run {run_id} changed concurrently; reload and retry")
            return new

    def append_lookup(self, data: dict[str, Any]) -> LookupEntry:
        if "id" in data:
            raise ValidationError("id: assigned automatically")
        entry = from_dict(LookupEntry, {**data, "at": self._ts()})
        with self._tx():
            if entry.run_id is not None and self.get(Run, entry.run_id) is None:
                raise ValidationError(f"run_id: run {entry.run_id} does not exist")
            self._save(entry)
            new_id = self._db.execute("SELECT last_insert_rowid()").fetchone()[0]
            return dataclasses.replace(entry, id=new_id)

    def credits_spent(
        self, *, since: str | None = None, domain: str | None = None, provider: str | None = None
    ) -> int:
        clauses, args = [], []
        for col, op, val in (
            ("at", ">=", since),
            ("domain", "=", domain),
            ("provider", "=", provider),
        ):
            if val is not None:
                clauses.append(f"{col} {op} ?")
                args.append(val)
        where = " AND ".join(clauses) or "1"
        row = self._db.execute(
            f"SELECT COALESCE(SUM(credits), 0) FROM lookup_ledger WHERE {where}", args
        ).fetchone()
        return int(row[0])
