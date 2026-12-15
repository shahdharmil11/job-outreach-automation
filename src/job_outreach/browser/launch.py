"""The app's own Chrome: a separate profile with a loopback debugging port.

Runs attach to this window instead of Dharmil's everyday Chrome, so no run waits for an "Allow
remote debugging" click, and the debugging port never exposes his other signed-in sites. He signs
in to Jobright here once; the profile folder (git-ignored) keeps the session. LinkedIn is never
opened here: LinkedIn restricts accounts that automated tools drive.
"""

from __future__ import annotations

import os
import subprocess
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path

PORT = int(os.environ.get("OUTREACH_CHROME_PORT", "9333"))
CHROME_BIN = os.environ.get(
    "OUTREACH_CHROME_BIN", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
)
START_PAGES = ("https://jobright.ai/jobs/recommend",)


class ChromeUnavailable(RuntimeError):
    """The app's Chrome is not running and could not be started."""


def is_up(port: int = PORT, timeout: float = 1.0) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=timeout) as r:
            return r.status == 200
    except (urllib.error.URLError, OSError, ValueError):
        return False


def chrome_argv(profile: Path, port: int = PORT, chrome_bin: str = CHROME_BIN) -> list[str]:
    return [
        chrome_bin,
        f"--user-data-dir={profile.resolve()}",
        f"--remote-debugging-port={port}",
        "--remote-debugging-address=127.0.0.1",
        "--no-first-run",
        "--no-default-browser-check",
        # background tabs must keep loading lists while Dharmil works in other windows
        "--disable-background-timer-throttling",
        "--disable-backgrounding-occluded-windows",
        "--disable-renderer-backgrounding",
        *START_PAGES,
    ]


def ensure_chrome(
    profile: Path,
    *,
    port: int = PORT,
    up: Callable[[int], bool] = is_up,
    spawn: Callable[[list[str]], object] | None = None,
    wait_seconds: float = 20.0,
    sleep: Callable[[float], None] = time.sleep,
) -> bool:
    """Start the app's Chrome if needed. Returns True when it had to be started."""
    if up(port):
        return False
    profile.mkdir(parents=True, exist_ok=True)
    try:
        (spawn or _spawn)(chrome_argv(profile, port))
    except OSError as exc:
        raise ChromeUnavailable(f"could not start Chrome: {exc}") from exc
    for _ in range(max(1, int(wait_seconds / 0.5))):
        if up(port):
            return True
        sleep(0.5)
    raise ChromeUnavailable(f"Chrome started but port {port} never answered")


def _spawn(argv: list[str]) -> object:
    return subprocess.Popen(
        argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True
    )
