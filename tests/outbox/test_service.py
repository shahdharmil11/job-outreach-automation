import dataclasses
import json

import pytest
from outbox_helpers import add_person

from job_outreach.models import (
    Channel,
    Company,
    EmailAddress,
    Message,
    MessageStatus,
    ValidationError,
)
from job_outreach.outbox.service import OutboxService, SendJournal
from job_outreach.outbox.settings import Settings
from job_outreach.store import IllegalTransition


def msgs(repo, **f):
    return repo.list(Message, **f)


# --- drafting ------------------------------------------------------------------------------------


def test_drafts_email_and_linkedin_for_approved_people_only(box, repo):
    add_person(repo, "jane")
    add_person(repo, "rick", status="found")
    report = box.create_drafts()
    keys = sorted(m.key for m in msgs(repo))
    assert keys == ["jane:email:0", "jane:linkedin_invite:0"]
    assert report.created == keys
    email = repo.get(Message, "jane:email:0")
    assert email.subject == "an engineering role at Stripe"  # no role on file: generic
    assert "Hi Jane" in email.body and "payments infra" in email.body
    assert email.sender_account in ("a", "b") and email.status is MessageStatus.DRAFT


def test_first_degree_connections_get_a_dm_not_an_invite(box, repo):
    add_person(repo, "jane", degree=1)
    box.create_drafts()
    assert repo.get(Message, "jane:linkedin_dm:0") is not None
    assert repo.get(Message, "jane:linkedin_invite:0") is None


def test_drafting_is_idempotent_and_keeps_edits(box, repo):
    add_person(repo)
    box.create_drafts()
    box.edit("jane:email:0", subject="My subject", body="My body")
    again = box.create_drafts()
    assert again.created == []
    assert repo.get(Message, "jane:email:0").subject == "My subject"


def test_no_email_address_skips_email_with_a_reason(box, repo):
    add_person(repo, email=False)
    repo.upsert(Company, {"domain": "stripe.com", "email_pattern": "{f}{last}"})  # back to a guess
    report = box.create_drafts()
    assert report.created == ["jane:linkedin_invite:0"]
    assert report.skipped == [("jane", "no email address on file")]


def test_address_is_derived_from_a_confirmed_pattern(box, repo):
    add_person(repo, email=False)
    assert "jane:email:0" in box.create_drafts().created
    address = repo.get(EmailAddress, "jane")
    assert (address.address, address.origin) == ("jane.doe@stripe.com", "derived")


def test_email_reuses_the_researched_note_for_the_role(repo, settings, mail, clock, tmp_path):
    add_person(repo)
    repo.upsert(
        Message,
        {"person_id": "jane", "channel": "linkedin_invite", "step": 0, "template_id": "research",
         "body": "Hi Jane, I saw the FDE role on your team. Can we talk? Dharmil"},
    )  # fmt: skip
    s = dataclasses.replace(settings, email_body="Hi {first},\n\n{note}\n\n{signature}")
    box = OutboxService(repo, lambda: s, mail, now=clock, journal=SendJournal(tmp_path / "j"))
    box.create_drafts()
    assert repo.get(Message, "jane:email:0").body == (
        "Hi Jane,\n\nI saw the FDE role on your team. Can we talk?\n\nDharmil"
    )


def test_note_field_without_research_blocks_approval(repo, settings, mail, clock, tmp_path):
    add_person(repo)
    s = dataclasses.replace(settings, email_body="{note}")
    box = OutboxService(repo, lambda: s, mail, now=clock, journal=SendJournal(tmp_path / "j"))
    box.create_drafts()
    with pytest.raises(ValidationError, match="replace it first"):
        box.approve("jane:email:0")


def test_verified_address_is_sendable_without_a_confirmed_pattern(box, repo, mail):
    add_person(repo, email=False)
    repo.upsert(Company, {"domain": "stripe.com", "email_pattern": "{f}{last}"})
    repo.upsert(EmailAddress, {"person_id": "jane", "address": "jdoe@stripe.com",
                               "origin": "lookup", "status": "verified",
                               "verified_by": "rocketreach"})  # fmt: skip
    box.create_drafts()
    box.approve("jane:email:0")
    box.send_email("jane:email:0")
    assert len(mail.sent) == 1


def test_senders_are_balanced_and_sticky(box, repo):
    for p in ("p1", "p2", "p3", "p4"):
        add_person(repo, p)
    box.create_drafts()
    by = [repo.get(Message, f"{p}:email:0").sender_account for p in ("p1", "p2", "p3", "p4")]
    assert by == ["a", "b", "a", "b"]


def test_drafting_needs_a_sender_account(box, repo, settings):
    add_person(repo)
    box._settings = lambda: Settings()
    with pytest.raises(ValidationError, match="sender"):
        box.create_drafts()


def test_role_context_is_used_when_the_person_has_a_role(box, repo):
    repo.upsert(
        __import__("job_outreach.models", fromlist=["Role"]).Role,
        {
            "source": "jobright",
            "source_job_id": "1",
            "company": "Stripe",
            "company_domain": "stripe.com",
            "title": "Backend Engineer",
            "job_url": "https://jobright.ai/jobs/1",
        },
    )
    add_person(repo)
    repo.upsert(
        __import__("job_outreach.models", fromlist=["Person"]).Person,
        {"linkedin_id": "jane", "role_key": "jobright:1"},
    )
    box.create_drafts()
    assert repo.get(Message, "jane:email:0").subject == "Backend Engineer at Stripe"


# --- approval ------------------------------------------------------------------------------------


def test_approve_blocks_unfilled_placeholders(box, repo):
    add_person(repo)
    box.create_drafts()
    box.edit("jane:email:0", body="Hi [[EDIT ME: say something]]")
    with pytest.raises(ValidationError, match=r"\[\[EDIT ME"):
        box.approve("jane:email:0")


def test_approve_enforces_invite_limit(box, repo):
    add_person(repo)
    box.create_drafts()
    box.edit("jane:linkedin_invite:0", body="x" * 301)
    with pytest.raises(ValidationError, match="300"):
        box.approve("jane:linkedin_invite:0")


def test_approve_checks_resume_exists(box, repo, pdf):
    add_person(repo)
    box.create_drafts()
    pdf.unlink()
    with pytest.raises(ValidationError, match="resume"):
        box.approve("jane:email:0")


def test_approve_then_edit_goes_back_to_draft(box, repo):
    add_person(repo)
    box.create_drafts()
    box.approve("jane:email:0")
    assert repo.get(Message, "jane:email:0").status is MessageStatus.APPROVED
    box.edit("jane:email:0", body="Changed")
    assert repo.get(Message, "jane:email:0").status is MessageStatus.DRAFT


def test_unapprove_and_stop(box, repo):
    add_person(repo)
    box.create_drafts()
    box.approve("jane:email:0")
    box.unapprove("jane:email:0")
    assert repo.get(Message, "jane:email:0").status is MessageStatus.DRAFT
    box.stop("jane:email:0")
    assert repo.get(Message, "jane:email:0").status is MessageStatus.STOPPED


# --- sending email -------------------------------------------------------------------------------


def ready(box, repo, pid="jane"):
    add_person(repo, pid)
    box.create_drafts()
    box.approve(f"{pid}:email:0")
    return f"{pid}:email:0"


def test_send_email_sends_marks_sent_and_stores_thread(box, repo, mail):
    key = ready(box, repo)
    box.send_email(key)
    m = repo.get(Message, key)
    assert m.status is MessageStatus.SENT and m.gmail_thread_id == "thread-1"
    sender, raw, thread = mail.sent[0]
    assert sender == m.sender_account and thread is None
    assert b"resume.pdf" in raw and b"jane.doe@stripe.com" in raw


def test_send_refuses_unapproved(box, repo, mail):
    add_person(repo)
    box.create_drafts()
    with pytest.raises(ValidationError, match="approved"):
        box.send_email("jane:email:0")
    assert mail.sent == []


def test_send_refused_outside_the_window(box, repo, mail, clock):
    key = ready(box, repo)
    clock.advance(hours=10)  # 20:00 New York
    with pytest.raises(ValidationError, match="window"):
        box.send_email(key)
    assert mail.sent == []


def test_send_respects_the_sender_cap(box, repo, mail, settings):
    box._settings = lambda: Settings(**{**settings.__dict__, "ramp_start": 1, "ramp_step": 0})
    keys = [ready(box, repo, f"p{i}") for i in range(4)]
    senders = {repo.get(Message, k).sender_account for k in keys}
    assert senders == {"a", "b"}
    report = box.send_batch()
    assert len(report.sent) == 2  # one per sender
    assert len(report.deferred) == 2
    assert "cap" in report.deferred[0][1]


def test_company_cap_defers_extra_people_at_one_company(box, repo, mail, settings):
    box._settings = lambda: Settings(**{**settings.__dict__, "max_per_company_per_day": 1})
    ready(box, repo, "p1")
    ready(box, repo, "p2")
    report = box.send_batch()
    assert len(report.sent) == 1
    assert "company" in report.deferred[0][1]


def test_failed_gmail_send_leaves_the_message_approved_and_retryable(box, repo, mail):
    key = ready(box, repo)
    mail.fail_next = RuntimeError("Gmail send failed (403): Rate Limit Exceeded")
    with pytest.raises(RuntimeError):
        box.send_email(key)
    assert repo.get(Message, key).status is MessageStatus.APPROVED
    box.send_email(key)  # journal was cancelled, so a retry is allowed
    assert repo.get(Message, key).status is MessageStatus.SENT


def test_unknown_send_outcome_blocks_a_resend(box, repo, mail):
    key = ready(box, repo)
    mail.fail_next = TimeoutError("read timed out")  # may or may not have been delivered
    with pytest.raises(ValidationError, match="unknown"):
        box.send_email(key)
    assert key in box.unfinished_sends()
    with pytest.raises(ValidationError, match="Gmail"):
        box.send_email(key)
    assert len(mail.sent) == 0
    box.resolve_unfinished(key, was_sent=False)
    box.send_email(key)
    assert len(mail.sent) == 1


def test_resolve_unfinished_as_sent_marks_it_sent(box, repo, mail):
    key = ready(box, repo)
    mail.fail_next = TimeoutError("boom")
    with pytest.raises(ValidationError):
        box.send_email(key)
    box.resolve_unfinished(key, was_sent=True)
    assert repo.get(Message, key).status is MessageStatus.SENT
    assert box.unfinished_sends() == []


def test_send_does_not_send_to_a_bounced_address(box, repo, mail):
    key = ready(box, repo)
    from job_outreach.models import EmailAddress

    repo.upsert(
        EmailAddress,
        {
            "person_id": "jane",
            "address": "jane.doe@stripe.com",
            "origin": "derived",
            "status": "bounced",
        },
    )
    with pytest.raises(IllegalTransition, match="bounced"):
        box.send_email(key)
    assert mail.sent == []


def test_journal_survives_restart(tmp_path):
    j = SendJournal(tmp_path / "j.jsonl")
    j.begin("k1", "t")
    j.begin("k2", "t")
    j.done("k1", "t")
    assert SendJournal(tmp_path / "j.jsonl").pending() == ["k2"]
    assert all(json.loads(line) for line in (tmp_path / "j.jsonl").read_text().splitlines())


# --- follow-ups ----------------------------------------------------------------------------------


def test_followup_drafted_after_wait_with_same_sender_and_thread(box, repo, mail, clock):
    key = ready(box, repo)
    box.send_email(key)
    clock.advance(days=3)
    assert box.create_followups().created == []
    clock.advance(days=1)
    report = box.create_followups()
    assert report.created == ["jane:email:1"]
    f = repo.get(Message, "jane:email:1")
    first = repo.get(Message, key)
    assert f.sender_account == first.sender_account and f.status is MessageStatus.DRAFT
    assert f.subject == f"Re: {first.subject}"


def test_followup_sends_in_the_same_thread_without_attachment(box, repo, mail, clock):
    key = ready(box, repo)
    box.send_email(key)
    clock.advance(days=4)
    box.create_followups()
    box.approve("jane:email:1")
    box.send_email("jane:email:1")
    _sender, raw, thread = mail.sent[1]
    assert thread == "thread-1"
    assert b"In-Reply-To: <fake-1@fake.test>" in raw
    assert b"resume.pdf" not in raw
    assert repo.get(Message, "jane:email:1").gmail_thread_id == "thread-1"


def test_followup_uses_the_step0_sender_even_if_limits_differ(box, repo, mail, clock):
    key = ready(box, repo)
    box.send_email(key)
    clock.advance(days=4)
    box.create_followups()
    box.approve("jane:email:1")
    box.send_email("jane:email:1")
    assert mail.sent[0][0] == mail.sent[1][0]


def test_reply_in_thread_stops_followups(box, repo, mail, clock):
    key = ready(box, repo)
    box.send_email(key)
    mail.simulate_reply("thread-1", "Jane.Doe@stripe.com")
    clock.advance(days=4)
    box.create_followups()
    box.approve("jane:email:1")
    with pytest.raises(ValidationError, match="replied"):
        box.send_email("jane:email:1")
    assert repo.get(Message, key).status is MessageStatus.REPLIED
    assert repo.get(Message, "jane:email:1").status is MessageStatus.STOPPED
    assert len(mail.sent) == 1


def test_no_followup_after_reply_or_after_step_two(box, repo, mail, clock):
    key = ready(box, repo)
    box.send_email(key)
    box.mark_replied(key)
    clock.advance(days=30)
    assert box.create_followups().created == []


def test_second_followup_waits_seven_days(box, repo, mail, clock):
    key = ready(box, repo)
    box.send_email(key)
    clock.advance(days=4)
    box.create_followups()
    box.approve("jane:email:1")
    box.send_email("jane:email:1")
    clock.advance(days=6)
    assert box.create_followups().created == []
    clock.advance(days=1)
    assert box.create_followups().created == ["jane:email:2"]
    clock.advance(days=28)  # stay on a weekday
    box.approve("jane:email:2")
    box.send_email("jane:email:2")
    assert box.create_followups().created == []  # nothing after step 2


# --- LinkedIn ------------------------------------------------------------------------------------


def approved_invites(box, repo, n):
    for i in range(n):
        add_person(repo, f"p{i}", email=False)
    box.create_drafts()
    for i in range(n):
        box.approve(f"p{i}:linkedin_invite:0")


def test_linkedin_batch_returns_only_approved_up_to_the_cap(box, repo, settings):
    box._settings = lambda: Settings(**{**settings.__dict__, "linkedin_daily_cap": 2})
    approved_invites(box, repo, 3)
    batch = box.linkedin_batch()
    assert len(batch) == 2 and all(m.status is MessageStatus.APPROVED for m in batch)


def test_queue_stops_at_the_cap_but_marking_a_real_send_always_records(box, repo, settings):
    box._settings = lambda: Settings(**{**settings.__dict__, "linkedin_daily_cap": 1})
    approved_invites(box, repo, 2)
    queue = box.linkedin_batch()
    assert [m.key for m in queue] == ["p0:linkedin_invite:0"]
    box.mark_linkedin_sent("p0:linkedin_invite:0")
    assert box.linkedin_batch() == []  # cap used: nothing more is offered
    # a send that already happened must still be recorded, or it would be offered (and sent) again
    box.mark_linkedin_sent("p1:linkedin_invite:0")
    assert repo.get(Message, "p1:linkedin_invite:0").status is MessageStatus.SENT


def test_mark_linkedin_sent_refuses_drafts_and_email(box, repo):
    add_person(repo)
    box.create_drafts()
    with pytest.raises(ValidationError, match="approved"):
        box.mark_linkedin_sent("jane:linkedin_invite:0")
    box.approve("jane:email:0")
    with pytest.raises(ValidationError, match="LinkedIn"):
        box.mark_linkedin_sent("jane:email:0")


def test_linkedin_outside_window_offers_nothing_but_still_records(box, repo, clock):
    approved_invites(box, repo, 1)
    clock.advance(hours=10)
    assert box.linkedin_batch() == []
    box.mark_linkedin_sent("p0:linkedin_invite:0")  # sent at 16:59, marked at 17:00
    assert repo.get(Message, "p0:linkedin_invite:0").status is MessageStatus.SENT


def test_channel_enum_used(repo):
    assert Channel.EMAIL.value == "email"


# --- review findings -----------------------------------------------------------------------------


def test_approve_refuses_when_content_changed_since_the_human_looked(box, repo):
    add_person(repo)
    box.create_drafts()
    seen = box.version(repo.get(Message, "jane:email:0"))
    box.edit("jane:email:0", body="Rewritten by a background run")
    with pytest.raises(ValidationError, match="changed"):
        box.approve("jane:email:0", version=seen)
    assert repo.get(Message, "jane:email:0").status is MessageStatus.DRAFT
    box.approve("jane:email:0", version=box.version(repo.get(Message, "jane:email:0")))


def test_attachment_outside_the_resume_folder_is_refused(box, repo, tmp_path):
    add_person(repo)
    box.create_drafts()
    secret = tmp_path.parent / "tax.pdf"
    secret.write_bytes(b"%PDF secret")
    repo.upsert(
        Message, {"person_id": "jane", "channel": "email", "step": 0, "attachment": str(secret)}
    )
    with pytest.raises(ValidationError, match="resume folder"):
        box.approve("jane:email:0")


def test_attachment_inside_the_resume_folder_is_allowed(box, repo, pdf):
    add_person(repo)
    box.create_drafts()
    other = pdf.parent / "resume-ml.pdf"
    other.write_bytes(b"%PDF other")
    repo.upsert(
        Message, {"person_id": "jane", "channel": "email", "step": 0, "attachment": str(other)}
    )
    box.approve("jane:email:0")
    box.send_email("jane:email:0")


def test_gmail_5xx_is_an_unknown_outcome_not_a_retryable_failure(box, repo, mail):
    from job_outreach.outbox.gmail import AmbiguousSend

    key = ready(box, repo)
    mail.fail_next = AmbiguousSend("Gmail send answered 503")
    with pytest.raises(ValidationError, match="unknown"):
        box.send_email(key)
    assert key in box.unfinished_sends()


def test_resolve_as_sent_keeps_the_thread_id_and_ignores_later_bounce(box, repo, mail):
    from job_outreach.models import EmailAddress

    key = ready(box, repo)
    mail.fail_next = TimeoutError("boom")
    with pytest.raises(ValidationError):
        box.send_email(key)
    repo.upsert(
        EmailAddress,
        {
            "person_id": "jane",
            "address": "jane.doe@stripe.com",
            "origin": "derived",
            "status": "bounced",
        },
    )
    box.resolve_unfinished(key, was_sent=True, thread_id="T-real")
    m = repo.get(Message, key)
    assert m.status is MessageStatus.SENT and m.gmail_thread_id == "T-real"
    assert box.unfinished_sends() == []


def test_resolve_as_sent_when_already_recorded_just_clears_the_flag(box, repo, mail):
    key = ready(box, repo)
    box._journal.begin(key, "t")
    repo.transition_message(key, MessageStatus.SENT, gmail_thread_id="T1")
    box.resolve_unfinished(key, was_sent=True)
    assert box.unfinished_sends() == []
