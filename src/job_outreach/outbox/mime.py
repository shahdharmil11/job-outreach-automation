"""Build the RFC 2822 message. Pure apart from reading the resume file."""

from __future__ import annotations

from collections.abc import Sequence
from email.message import EmailMessage
from email.utils import make_msgid
from pathlib import Path

from job_outreach.models import ValidationError

MAX_ATTACHMENT_BYTES = 20 * 1024 * 1024  # Gmail's limit is 25 MB; keep headroom for encoding


def _header(name: str, value: str) -> str:
    if "\r" in value or "\n" in value:
        raise ValidationError(f"{name}: must not contain a line break")
    return value


def build_email(
    *,
    sender: str,
    to: str,
    subject: str,
    body: str,
    pdf: Path | None,
    in_reply_to: str | None = None,
    references: Sequence[str] = (),
) -> bytes:
    msg = EmailMessage()
    msg["From"] = _header("sender", sender)
    msg["To"] = _header("to", to)
    msg["Subject"] = _header("subject", subject)
    msg["Message-ID"] = make_msgid(domain=sender.rsplit("@", 1)[-1].rstrip(">"))
    if in_reply_to:
        msg["In-Reply-To"] = _header("in_reply_to", in_reply_to)
    if references:
        msg["References"] = _header("references", " ".join(references))
    msg.set_content(body)
    if pdf is not None:
        path = Path(pdf)
        if not path.is_file():
            raise ValidationError(f"resume not found at {path}; set it in Settings")
        if path.suffix.lower() != ".pdf":
            raise ValidationError(f"{path.name}: the attachment must be a PDF")
        data = path.read_bytes()
        if len(data) > MAX_ATTACHMENT_BYTES:
            raise ValidationError(f"{path.name}: attachment is over 20 MB")
        msg.add_attachment(data, maintype="application", subtype="pdf", filename=path.name)
    return bytes(msg)
