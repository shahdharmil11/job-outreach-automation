from datetime import UTC, datetime, timedelta

import pytest

from job_outreach.outbox.gmail import FakeMailClient
from job_outreach.outbox.service import OutboxService, SendJournal
from job_outreach.outbox.settings import Sender, Settings
from job_outreach.store import Repo

NOW = datetime(2026, 12, 14, 15, 0, tzinfo=UTC)  # Monday 10:00 in New York


class Clock:
    def __init__(self, now=NOW):
        self.now = now

    def __call__(self):
        return self.now

    def advance(self, **kw):
        self.now += timedelta(**kw)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def pdf(tmp_path):
    p = tmp_path / "resume.pdf"
    p.write_bytes(b"%PDF-1.4 fake")
    return p


@pytest.fixture
def settings(pdf):
    return Settings(
        senders=(
            Sender(id="a", email="a@gmail.com", display_name="Dharmil", started_on="2026-12-01"),
            Sender(id="b", email="b@gmail.com", display_name="Dharmil", started_on="2026-12-01"),
        ),
        resume_path=str(pdf),
        signature="Dharmil",
        email_subject="{role_title} at {company}",
        email_body="Hi {first},\n\nI'd love to chat about {why}.\n\n{signature}",
        followup_body="Hi {first}, any thoughts?\n\n{signature}",
        linkedin_note="Hi {first}, I'd love to connect.",
        min_gap_seconds=0,
    )


@pytest.fixture
def repo(clock):
    r = Repo.open(":memory:", now=clock)
    yield r
    r.close()


@pytest.fixture
def mail():
    return FakeMailClient()


@pytest.fixture
def box(repo, settings, mail, clock, tmp_path):
    return OutboxService(
        repo,
        lambda: settings,
        mail,
        now=clock,
        journal=SendJournal(tmp_path / "journal.jsonl"),
        sleep=lambda s: None,
    )
