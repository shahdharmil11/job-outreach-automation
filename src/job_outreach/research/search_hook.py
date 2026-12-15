"""PreToolUse hook: meters RocketReach people searches.

They cost no credits, but the free plan allows 50 a month, so a run may not burn through them.
Exit 2 blocks the call and the reason is shown to Claude. Fails closed.
"""

from __future__ import annotations

import os
import sys

from job_outreach.research.guard import ViewGuard

DAILY, MONTHLY = 12, 50


def open_guard(path: str | None = None) -> ViewGuard:
    db = path or os.environ.get("PEOPLE_SEARCH_DB", "data/people-search.db")
    return ViewGuard(db, daily=DAILY, weekly=MONTHLY, long_days=30)


def decide(guard: ViewGuard) -> tuple[bool, str]:
    if guard.reserve(1):
        return True, ""
    left = guard.remaining()
    return False, (
        f"People-search budget spent (left today {left['day']}, this month {left['week']}). "
        "Continue with the people you already have and web search; do not retry."
    )


def main() -> None:
    try:
        ok, reason = decide(open_guard())
    except Exception as exc:
        ok, reason = False, f"people-search hook failed ({exc}); blocking"
    if not ok:
        print(reason, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
