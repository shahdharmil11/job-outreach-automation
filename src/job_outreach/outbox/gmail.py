"""Mail port plus the Gmail REST adapter and a fake. All network I/O lives here.

Per-account OAuth credentials sit in `<token_dir>/<sender id>.json` as
{"client_id", "client_secret", "refresh_token"} (git-ignored; never read by Claude).
Scopes the refresh token needs: gmail.send and gmail.readonly.
"""

from __future__ import annotations

import base64
import itertools
import json
import time
from dataclasses import dataclass
from email import message_from_bytes
from email.utils import parseaddr
from pathlib import Path
from typing import Protocol

import httpx

_TOKEN_URL = "https://oauth2.googleapis.com/token"
_API = "https://gmail.googleapis.com/gmail/v1/users/me"


class AmbiguousSend(Exception):
    """Gmail answered 5xx: the message may or may not have been accepted. Never retry blindly."""


@dataclass(frozen=True)
class SentMail:
    message_id: str
    thread_id: str
    rfc_message_id: str | None = None


@dataclass(frozen=True)
class ThreadMessage:
    rfc_message_id: str
    from_address: str


class MailClient(Protocol):
    def send(self, sender_id: str, raw: bytes, thread_id: str | None) -> SentMail: ...

    def thread_messages(self, sender_id: str, thread_id: str) -> list[ThreadMessage]: ...


class GmailClient:
    def __init__(self, token_dir: str | Path, http: httpx.Client | None = None) -> None:
        self._dir = Path(token_dir)
        self._http = http or httpx.Client(timeout=30.0)
        self._tokens: dict[str, tuple[str, float]] = {}

    def _access_token(self, sender_id: str) -> str:
        cached = self._tokens.get(sender_id)
        if cached and cached[1] > time.monotonic() + 60:
            return cached[0]
        path = self._dir / f"{sender_id}.json"
        if not path.is_file():
            raise RuntimeError(f"no Gmail token for sender {sender_id!r}: expected {path}")
        creds = json.loads(path.read_text())
        resp = self._http.post(
            _TOKEN_URL,
            data={
                "grant_type": "refresh_token",
                "client_id": creds["client_id"],
                "client_secret": creds["client_secret"],
                "refresh_token": creds["refresh_token"],
            },
        )
        data = self._json(resp, "token refresh")
        self._tokens[sender_id] = (data["access_token"], time.monotonic() + data["expires_in"])
        return data["access_token"]

    @staticmethod
    def _json(resp: httpx.Response, what: str, *, ambiguous_5xx: bool = False) -> dict:
        if resp.status_code >= 400:
            try:
                detail = resp.json().get("error")
                detail = detail.get("message") if isinstance(detail, dict) else detail
            except ValueError:
                detail = resp.text[:200]
            if ambiguous_5xx and resp.status_code >= 500:
                raise AmbiguousSend(f"Gmail {what} answered {resp.status_code}: {detail}")
            raise RuntimeError(f"Gmail {what} failed ({resp.status_code}): {detail}")
        return resp.json()

    def _auth(self, sender_id: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._access_token(sender_id)}"}

    def send(self, sender_id: str, raw: bytes, thread_id: str | None) -> SentMail:
        body: dict[str, str] = {"raw": base64.urlsafe_b64encode(raw).decode()}
        if thread_id:
            body["threadId"] = thread_id
        resp = self._http.post(f"{_API}/messages/send", json=body, headers=self._auth(sender_id))
        data = self._json(resp, "send", ambiguous_5xx=True)
        return SentMail(message_id=data["id"], thread_id=data["threadId"])

    def thread_messages(self, sender_id: str, thread_id: str) -> list[ThreadMessage]:
        resp = self._http.get(
            f"{_API}/threads/{thread_id}",
            params=[
                ("format", "metadata"),
                ("metadataHeaders", "From"),
                ("metadataHeaders", "Message-ID"),
            ],
            headers=self._auth(sender_id),
        )
        out = []
        for m in self._json(resp, "thread read").get("messages", []):
            headers = {
                h["name"].lower(): h["value"] for h in m.get("payload", {}).get("headers", [])
            }
            out.append(
                ThreadMessage(
                    rfc_message_id=headers.get("message-id", ""),
                    from_address=parseaddr(headers.get("from", ""))[1].lower(),
                )
            )
        return out


class FakeMailClient:
    """In-memory stand-in: records sends, keeps threads, lets a test simulate a reply."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, bytes, str | None]] = []
        self._threads: dict[str, list[ThreadMessage]] = {}
        self._ids = itertools.count(1)
        self.fail_next: Exception | None = None

    def send(self, sender_id: str, raw: bytes, thread_id: str | None) -> SentMail:
        if self.fail_next is not None:
            exc, self.fail_next = self.fail_next, None
            raise exc
        n = next(self._ids)
        thread = thread_id or f"thread-{n}"
        rfc = f"<fake-{n}@fake.test>"
        self.sent.append((sender_id, raw, thread_id))
        from_addr = parseaddr(message_from_bytes(raw)["From"] or "")[1] or f"{sender_id}@fake.test"
        self._threads.setdefault(thread, []).append(ThreadMessage(rfc, from_addr.lower()))
        return SentMail(message_id=f"m{n}", thread_id=thread, rfc_message_id=rfc)

    def thread_messages(self, sender_id: str, thread_id: str) -> list[ThreadMessage]:
        return list(self._threads.get(thread_id, []))

    def simulate_reply(self, thread_id: str, from_address: str) -> None:
        n = next(self._ids)
        self._threads.setdefault(thread_id, []).append(
            ThreadMessage(f"<reply-{n}@fake.test>", from_address.lower())
        )
