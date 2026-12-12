from datetime import UTC, datetime

import pytest

from job_outreach.models import (
    Company,
    EmailAddress,
    Message,
    MessageStatus,
    Person,
    Role,
    RunStatus,
    ValidationError,
)
from job_outreach.store import IllegalTransition, Repo

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)


@pytest.fixture
def repo():
    r = Repo.open(":memory:", now=lambda: NOW)
    yield r
    r.close()


ROLE = {
    "source": "jobright",
    "source_job_id": "1",
    "company": "Stripe",
    "company_domain": "stripe.com",
    "title": "SWE",
    "job_url": "https://jobright.ai/jobs/1",
}
CONFIRMED = {
    "domain": "stripe.com",
    "name": "Stripe",
    "status": "confirmed",
    "email_pattern": "{first}.{last}",
    "pattern_source": "provider",
    "mx_ok": True,
}
PERSON = {
    "linkedin_id": "jane",
    "full_name": "Jane Doe",
    "first": "Jane",
    "last": "Doe",
    "company_domain": "stripe.com",
    "title": "EM",
    "contact_type": "hiring_manager",
    "linkedin_url": "https://www.linkedin.com/in/jane",
}


def seed(repo, company=CONFIRMED, email=True):
    repo.upsert(Company, company)
    repo.upsert(Person, PERSON)
    if email:
        repo.upsert(
            EmailAddress,
            {"person_id": "jane", "address": "jane.doe@stripe.com", "origin": "derived"},
        )


def test_upsert_is_idempotent_and_sets_found_at(repo):
    a = repo.upsert(Role, ROLE)
    b = repo.upsert(Role, ROLE)
    assert a == b
    assert len(repo.list(Role)) == 1
    assert a.found_at == NOW.isoformat()


def test_upsert_merges_and_never_clobbers_with_empty(repo):
    repo.upsert(Role, ROLE | {"score": 0.8, "ats": "greenhouse"})
    r = repo.upsert(Role, {**ROLE, "score": 0.9, "ats": "", "location": None})
    assert r.score == 0.9
    assert r.ats == "greenhouse"
    assert r.found_at == NOW.isoformat()


def test_upsert_validates_merged_result(repo):
    repo.upsert(Role, ROLE)
    with pytest.raises(ValidationError):
        repo.upsert(Role, {**ROLE, "score": 7})
    assert repo.get(Role, "jobright:1").score is None


def test_list_filters(repo):
    repo.upsert(Role, ROLE)
    repo.upsert(Role, ROLE | {"source_job_id": "2", "status": "kept"})
    assert [r.source_job_id for r in repo.list(Role, status="kept")] == ["2"]
    with pytest.raises(ValidationError, match="filter"):
        repo.list(Role, nonsense="x")


def test_get_missing_returns_none(repo):
    assert repo.get(Role, "nope") is None


def test_person_requires_company(repo):
    with pytest.raises(ValidationError, match="company.*stripe.com"):
        repo.upsert(Person, PERSON)


def test_email_requires_person_and_matching_domain(repo):
    with pytest.raises(ValidationError, match="person"):
        repo.upsert(
            EmailAddress, {"person_id": "jane", "address": "j@stripe.com", "origin": "derived"}
        )
    seed(repo, email=False)
    with pytest.raises(ValidationError, match="domain"):
        repo.upsert(
            EmailAddress, {"person_id": "jane", "address": "j@other.com", "origin": "derived"}
        )


def email_msg(**kw):
    return {
        "person_id": "jane",
        "channel": "email",
        "step": 0,
        "sender_account": "main",
        "subject": "Hi",
        "body": "Hello",
    } | kw


def test_message_cannot_set_lifecycle_fields_via_upsert(repo):
    seed(repo)
    with pytest.raises(ValidationError, match="status"):
        repo.upsert(Message, email_msg(status="sent"))


def test_message_lifecycle_draft_approved_sent(repo):
    seed(repo)
    m = repo.upsert(Message, email_msg())
    assert m.status is MessageStatus.DRAFT
    assert repo.transition_message(m.key, MessageStatus.APPROVED).status is MessageStatus.APPROVED
    sent = repo.transition_message(m.key, MessageStatus.SENT, gmail_thread_id="t1")
    assert sent.status is MessageStatus.SENT
    assert sent.sent_at == NOW.isoformat()
    assert sent.gmail_thread_id == "t1"
    assert repo.transition_message(m.key, MessageStatus.REPLIED).status is MessageStatus.REPLIED


def test_draft_cannot_jump_to_sent(repo):
    seed(repo)
    m = repo.upsert(Message, email_msg())
    with pytest.raises(IllegalTransition, match="draft.*sent"):
        repo.transition_message(m.key, MessageStatus.SENT)


def test_sent_cannot_be_sent_twice(repo):
    seed(repo)
    m = repo.upsert(Message, email_msg())
    repo.transition_message(m.key, MessageStatus.APPROVED)
    repo.transition_message(m.key, MessageStatus.SENT)
    with pytest.raises(IllegalTransition):
        repo.transition_message(m.key, MessageStatus.SENT)


def test_sent_message_is_frozen_against_upsert(repo):
    seed(repo)
    m = repo.upsert(Message, email_msg())
    repo.transition_message(m.key, MessageStatus.APPROVED)
    repo.transition_message(m.key, MessageStatus.SENT)
    with pytest.raises(ValidationError, match="sent"):
        repo.upsert(Message, email_msg(body="changed"))


def test_editing_approved_message_sends_it_back_to_draft(repo):
    seed(repo)
    m = repo.upsert(Message, email_msg())
    repo.transition_message(m.key, MessageStatus.APPROVED)
    edited = repo.upsert(Message, email_msg(body="new text"))
    assert edited.status is MessageStatus.DRAFT


def test_email_approval_needs_confirmed_pattern(repo):
    seed(repo, company=CONFIRMED | {"status": "guessed", "pattern_source": "samples"})
    m = repo.upsert(Message, email_msg())
    with pytest.raises(IllegalTransition, match="pattern"):
        repo.transition_message(m.key, MessageStatus.APPROVED)


def test_email_approval_needs_mx(repo):
    seed(repo, company=CONFIRMED | {"mx_ok": False})
    m = repo.upsert(Message, email_msg())
    with pytest.raises(IllegalTransition, match="mail server"):
        repo.transition_message(m.key, MessageStatus.APPROVED)


def test_email_approval_needs_address_and_subject(repo):
    seed(repo, email=False)
    m = repo.upsert(Message, email_msg(subject=None))
    with pytest.raises(IllegalTransition, match="address"):
        repo.transition_message(m.key, MessageStatus.APPROVED)
    repo.upsert(
        EmailAddress, {"person_id": "jane", "address": "jane.doe@stripe.com", "origin": "derived"}
    )
    with pytest.raises(IllegalTransition, match="subject"):
        repo.transition_message(m.key, MessageStatus.APPROVED)


def test_bounced_address_blocks_approval(repo):
    seed(repo)
    repo.upsert(
        EmailAddress,
        {
            "person_id": "jane",
            "address": "jane.doe@stripe.com",
            "origin": "derived",
            "status": "bounced",
        },
    )
    m = repo.upsert(Message, email_msg())
    with pytest.raises(IllegalTransition, match="bounced"):
        repo.transition_message(m.key, MessageStatus.APPROVED)


def test_linkedin_message_skips_email_checks(repo):
    seed(repo, company=CONFIRMED | {"status": "unknown", "email_pattern": None}, email=False)
    m = repo.upsert(
        Message, {"person_id": "jane", "channel": "linkedin_invite", "step": 0, "body": "Hi"}
    )
    assert repo.transition_message(m.key, MessageStatus.APPROVED).status is MessageStatus.APPROVED


def test_followup_sender_is_sticky(repo):
    seed(repo)
    repo.upsert(Message, email_msg(sender_account="main"))
    with pytest.raises(ValidationError, match="sender"):
        repo.upsert(Message, email_msg(step=1, sender_account="other"))
    inherited = repo.upsert(Message, email_msg(step=1, sender_account=None))
    assert inherited.sender_account == "main"


def test_followup_needs_step0(repo):
    seed(repo)
    with pytest.raises(ValidationError, match="step 0"):
        repo.upsert(Message, email_msg(step=1))


def test_run_lifecycle(repo):
    run = repo.create_run({"command": "/research", "args": "stripe.com", "model": "sonnet"})
    assert run.status is RunStatus.QUEUED and run.id
    r = repo.update_run(run.id, {"status": "running", "session_id": "s1"})
    assert r.status is RunStatus.RUNNING
    r = repo.update_run(run.id, {"status": "done", "turns": 5, "cost_usd": 1.2})
    assert r.ended_at == NOW.isoformat()
    with pytest.raises(IllegalTransition):
        repo.update_run(run.id, {"status": "running"})


def test_lookup_ledger_is_append_only(repo):
    e = repo.append_lookup(
        {"provider": "hunter", "domain": "stripe.com", "query": "domain", "credits": 1}
    )
    assert e.id and e.at == NOW.isoformat()
    assert repo.credits_spent(since="2026-12-12T00:00:00+00:00") == 1
    assert repo.credits_spent(domain="other.com") == 0
    with pytest.raises(Exception, match="append-only"):
        repo._db.execute("UPDATE lookup_ledger SET credits = 0")
    with pytest.raises(Exception, match="append-only"):
        repo._db.execute("DELETE FROM lookup_ledger")


def test_persists_to_file_and_migrates_once(tmp_path):
    p = tmp_path / "sub" / "o.db"
    r = Repo.open(p, now=lambda: NOW)
    r.upsert(Role, ROLE)
    r.close()
    r2 = Repo.open(p, now=lambda: NOW)
    assert len(r2.list(Role)) == 1
    r2.close()
