from datetime import UTC, datetime

from job_outreach.models import Channel, Message, MessageStatus
from job_outreach.outbox import limits
from job_outreach.outbox.settings import Sender, Settings

NY = "America/New_York"


def at(day, hour, minute=0):  # 2026-12-<day> hh:mm UTC
    return datetime(2026, 12, day, hour, minute, tzinfo=UTC)


def msg(person, channel=Channel.EMAIL, step=0, status=MessageStatus.SENT, sent=None, sender="a"):
    return Message(
        person_id=person,
        channel=channel,
        step=step,
        body="b",
        subject="s",
        sender_account=sender if channel is Channel.EMAIL else None,
        status=status,
        sent_at=sent.isoformat() if sent else None,
    )


S = Settings(senders=(Sender(id="a", email="a@x.com", started_on="2026-12-01", daily_cap=12),))


def test_ramp_grows_weekly_and_is_capped():
    a = S.senders[0]
    assert limits.effective_cap(a, S, at(1, 15)) == 5  # day 0
    assert limits.effective_cap(a, S, at(8, 15)) == 10  # one week in
    assert limits.effective_cap(a, S, at(22, 15)) == 12  # capped at daily_cap
    fresh = Sender(id="b", email="b@x.com")
    assert limits.effective_cap(fresh, S, at(1, 15)) == 5  # unknown start: stay at the floor


def test_in_window_uses_local_time_and_weekdays():
    assert limits.in_window(at(14, 15), S)  # Mon 10:00 NY
    assert not limits.in_window(at(14, 11), S)  # Mon 06:00 NY
    assert not limits.in_window(at(14, 23), S)  # Mon 18:00 NY
    assert not limits.in_window(at(12, 15), S)  # Saturday


def test_sent_today_counts_local_day_and_sender():
    msgs = [
        msg("p1", sent=at(14, 15)),
        msg("p2", sent=at(14, 16), sender="b"),
        msg("p3", sent=at(13, 15)),  # yesterday
        msg("p4", status=MessageStatus.APPROVED),
    ]
    assert limits.sent_today(msgs, at(14, 20), S, sender="a") == 1
    assert limits.sent_today(msgs, at(14, 20), S) == 2


def test_email_capacity_never_negative():
    msgs = [msg(f"p{i}", sent=at(14, 15)) for i in range(11)]
    assert limits.email_capacity(S.senders[0], msgs, at(14, 20), S) == 0  # cap is 10 here
    assert limits.email_capacity(S.senders[0], msgs[:2], at(14, 20), S) == 8


def test_linkedin_capacity_daily_and_rolling_week():
    daily = [msg(f"p{i}", Channel.LINKEDIN_INVITE, sent=at(14, 15)) for i in range(15)]
    assert limits.linkedin_capacity(daily, at(14, 20), S) == 0
    week = [msg(f"w{i}", Channel.LINKEDIN_DM, sent=at(10 + i % 4, 15)) for i in range(78)]
    assert limits.linkedin_capacity(week, at(14, 20), S) == 2  # weekly cap binds first
    assert limits.linkedin_capacity([], at(14, 20), S) == 15


def test_pick_sender_balances_by_load_and_is_stable():
    two = Settings(
        senders=(
            Sender(id="a", email="a@x.com", started_on="2026-12-01"),
            Sender(id="b", email="b@x.com", started_on="2026-12-01"),
        )
    )
    open_a = [msg(f"p{i}", status=MessageStatus.DRAFT, sender="a") for i in range(2)]
    assert limits.pick_sender(two, open_a, at(14, 15)).id == "b"
    assert limits.pick_sender(two, [], at(14, 15)).id == "a"  # tie: first listed


def test_pick_sender_needs_senders():
    import pytest

    from job_outreach.models import ValidationError

    with pytest.raises(ValidationError, match="Settings"):
        limits.pick_sender(Settings(), [], at(14, 15))


def test_followup_due():
    sent = at(10, 15)
    assert not limits.followup_due(sent, 1, S, at(13, 15))
    assert limits.followup_due(sent, 1, S, at(14, 15))  # 4 days
    assert not limits.followup_due(sent, 2, S, at(14, 15))  # step 2 waits 7 days
    assert limits.followup_due(sent, 2, S, at(17, 15))
