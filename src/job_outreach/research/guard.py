"""LinkedIn page-view budget. Every profile/search page the agent opens is reserved first."""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

DEFAULT_DAILY = 60
DEFAULT_WEEKLY = 250


class ViewGuard:
    def __init__(
        self,
        path: str | Path = ":memory:",
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        daily: int = DEFAULT_DAILY,
        weekly: int = DEFAULT_WEEKLY,
        long_days: int = 7,
    ) -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self._db.execute("PRAGMA busy_timeout = 5000")
        self._db.execute("CREATE TABLE IF NOT EXISTS views (at TEXT NOT NULL, n INTEGER NOT NULL)")
        self._now, self._daily, self._weekly = now, daily, weekly
        self._long = timedelta(days=long_days)
        self._lock = threading.Lock()

    def _used(self, since: datetime) -> int:
        row = self._db.execute(
            "SELECT COALESCE(SUM(n), 0) FROM views WHERE at >= ?", (since.isoformat(),)
        ).fetchone()
        return row[0]

    def _windows(self) -> tuple[int, int]:
        now = self._now()
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        day = max(0, self._daily - self._used(day_start))
        week = max(0, self._weekly - self._used(now - self._long))
        return day, week

    def remaining(self) -> dict[str, int]:
        with self._lock:
            day, week = self._windows()
        return {"day": day, "week": week}

    def reserve(self, n: int) -> int:
        """Reserve up to `n` page views; returns how many were granted (0 means stop)."""
        if n <= 0:
            return 0
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                day, week = self._windows()
                granted = min(n, day, week)
                if granted:
                    self._db.execute(
                        "INSERT INTO views (at, n) VALUES (?, ?)",
                        (self._now().isoformat(), granted),
                    )
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            return granted
