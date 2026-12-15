from datetime import UTC, datetime, timedelta

from job_outreach.research.guard import ViewGuard
from job_outreach.research.search_hook import DAILY, MONTHLY, decide, open_guard


def test_people_searches_stop_at_the_daily_and_30_day_limits():
    clock = [datetime(2026, 12, 1, 10, tzinfo=UTC)]
    guard = ViewGuard(":memory:", now=lambda: clock[0], daily=DAILY, weekly=MONTHLY, long_days=30)
    used = 0
    for _ in range(10):
        while decide(guard)[0]:
            used += 1
        clock[0] += timedelta(days=1)
    assert used == MONTHLY
    ok, reason = decide(guard)
    assert not ok and "do not retry" in reason
    clock[0] += timedelta(days=30)
    assert decide(guard)[0]


def test_open_guard_uses_its_own_file(tmp_path):
    path = tmp_path / "searches.db"
    assert decide(open_guard(str(path)))[0] and path.exists()
