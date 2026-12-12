from datetime import UTC, datetime, timedelta

from job_outreach.research.guard import ViewGuard


def make(now, **kw):
    clock = {"t": now}
    return ViewGuard(":memory:", now=lambda: clock["t"], **kw), clock


T0 = datetime(2026, 12, 14, 10, 0, tzinfo=UTC)  # a Monday


def test_grants_up_to_daily_cap_then_zero():
    g, _ = make(T0, daily=10, weekly=100)
    assert g.reserve(6) == 6
    assert g.reserve(6) == 4
    assert g.reserve(1) == 0
    assert g.remaining() == {"day": 0, "week": 90}


def test_next_day_resets_daily_not_weekly():
    g, clock = make(T0, daily=10, weekly=12)
    assert g.reserve(10) == 10
    clock["t"] = T0 + timedelta(days=1)
    assert g.remaining() == {"day": 10, "week": 2}
    assert g.reserve(5) == 2


def test_weekly_window_rolls_over_seven_days():
    g, clock = make(T0, daily=10, weekly=10)
    g.reserve(10)
    clock["t"] = T0 + timedelta(days=7, minutes=1)
    assert g.remaining() == {"day": 10, "week": 10}


def test_negative_or_zero_reserve_is_zero():
    g, _ = make(T0)
    assert g.reserve(0) == 0 and g.reserve(-3) == 0


def test_persists_across_instances(tmp_path):
    p = tmp_path / "r.db"
    ViewGuard(p, now=lambda: T0, daily=5, weekly=50).reserve(3)
    assert ViewGuard(p, now=lambda: T0, daily=5, weekly=50).remaining()["day"] == 2
