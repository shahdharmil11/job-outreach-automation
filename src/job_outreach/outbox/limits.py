"""Send-time rules as pure functions: windows, spam-aware caps, sender choice, follow-up timing."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from job_outreach.models import Channel, Message, MessageStatus, ValidationError
from job_outreach.outbox.settings import Sender, Settings

_LINKEDIN = (Channel.LINKEDIN_INVITE, Channel.LINKEDIN_DM)


def _local(now: datetime, settings: Settings) -> datetime:
    return now.astimezone(ZoneInfo(settings.timezone))


def _sent_at(m: Message) -> datetime | None:
    if not m.sent_at:
        return None
    dt = datetime.fromisoformat(m.sent_at)
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def effective_cap(sender: Sender, settings: Settings, now: datetime) -> int:
    """Warm-up: start low, add `ramp_step` per full week since the account began, up to its cap."""
    cap = settings.ramp_start
    if sender.started_on:
        weeks = (_local(now, settings).date() - date.fromisoformat(sender.started_on)).days // 7
        cap += settings.ramp_step * max(0, weeks)
    return min(sender.daily_cap, cap)


def in_window(now: datetime, settings: Settings) -> bool:
    local = _local(now, settings)
    if settings.weekdays_only and local.weekday() >= 5:
        return False
    return settings.window_start_hour <= local.hour < settings.window_end_hour


def sent_today(
    messages: Iterable[Message],
    now: datetime,
    settings: Settings,
    *,
    sender: str | None = None,
    channels: tuple[Channel, ...] | None = None,
) -> int:
    today = _local(now, settings).date()
    count = 0
    for m in messages:
        at = _sent_at(m)
        if m.status is not MessageStatus.SENT and at is None:
            continue
        if at is None or _local(at, settings).date() != today:
            continue
        if sender is not None and m.sender_account != sender:
            continue
        if channels is not None and m.channel not in channels:
            continue
        count += 1
    return count


def email_capacity(
    sender: Sender, messages: Iterable[Message], now: datetime, settings: Settings
) -> int:
    used = sent_today(messages, now, settings, sender=sender.id, channels=(Channel.EMAIL,))
    return max(0, effective_cap(sender, settings, now) - used)


def linkedin_capacity(messages: Iterable[Message], now: datetime, settings: Settings) -> int:
    """Remaining LinkedIn sends: the daily cap and a rolling 7-day cap, whichever binds first."""
    msgs = [m for m in messages if m.channel in _LINKEDIN]
    daily = settings.linkedin_daily_cap - sent_today(msgs, now, settings, channels=_LINKEDIN)
    since = now - timedelta(days=7)
    week = sum(1 for m in msgs if (at := _sent_at(m)) is not None and at > since)
    return max(0, min(daily, settings.linkedin_weekly_cap - week))


def pick_sender(settings: Settings, messages: Iterable[Message], now: datetime) -> Sender:
    """One sender per contact, fixed at step 0: the account with the lightest load today."""
    if not settings.senders:
        raise ValidationError("no sender accounts: add at least one Gmail account in Settings")
    msgs = [m for m in messages if m.channel is Channel.EMAIL]
    open_status = (MessageStatus.DRAFT, MessageStatus.APPROVED)

    def load(s: Sender) -> float:
        queued = sum(1 for m in msgs if m.sender_account == s.id and m.status in open_status)
        sent = sent_today(msgs, now, settings, sender=s.id)
        return (queued + sent) / effective_cap(s, settings, now)

    return min(settings.senders, key=load)  # min is stable: ties keep the listed order


def followup_due(prev_sent: datetime, step: int, settings: Settings, now: datetime) -> bool:
    """Step 1 waits followup_days[0] after step 0 was sent; step 2 waits [1] after step 1."""
    return now >= prev_sent + timedelta(days=settings.followup_days[step - 1])
