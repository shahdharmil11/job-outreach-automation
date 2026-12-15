from pathlib import Path

import pytest

from job_outreach.browser.launch import ChromeUnavailable, chrome_argv, ensure_chrome


def test_argv_uses_its_own_profile_and_loopback_only():
    argv = chrome_argv(Path("/x/profile"), 9333, "/bin/chrome")
    assert argv[0] == "/bin/chrome"
    assert "--user-data-dir=/x/profile" in argv
    assert "--remote-debugging-port=9333" in argv
    assert "--remote-debugging-address=127.0.0.1" in argv


def test_running_chrome_is_reused(tmp_path):
    spawned = []
    assert ensure_chrome(tmp_path, up=lambda _p: True, spawn=spawned.append) is False
    assert spawned == []


def test_starts_chrome_and_waits_for_the_port(tmp_path):
    answers = iter([False, False, True])
    spawned = []
    started = ensure_chrome(
        tmp_path / "p", up=lambda _p: next(answers), spawn=spawned.append, sleep=lambda _s: None
    )
    assert started and len(spawned) == 1 and (tmp_path / "p").is_dir()


def test_gives_a_clear_error_when_the_port_never_answers(tmp_path):
    with pytest.raises(ChromeUnavailable, match="never answered"):
        ensure_chrome(
            tmp_path, up=lambda _p: False, spawn=lambda _a: None, sleep=lambda _s: None,
            wait_seconds=1,
        )  # fmt: skip


def test_missing_chrome_is_a_clear_error(tmp_path):
    def boom(_argv):
        raise FileNotFoundError("no chrome")

    with pytest.raises(ChromeUnavailable, match="could not start"):
        ensure_chrome(tmp_path, up=lambda _p: False, spawn=boom)
