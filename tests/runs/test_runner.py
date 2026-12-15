import json
import os
import stat
import time

import pytest

from job_outreach.runs.models import Run, RunStatus
from job_outreach.runs.runner import ClaudeCliRunner, FakeRunner, build_argv


def make_run(command="daily", arg=None):
    return Run(
        id=1, command=command, arg=arg, model="sonnet", status=RunStatus.RUNNING,
        queued_at="t", started_at="t",
    )  # fmt: skip


def test_build_argv_is_a_list_with_stream_json_flags():
    argv = build_argv("claude", make_run("research", "stripe.com"))
    assert argv[:3] == ["claude", "-p", "/research stripe.com"]
    assert "--output-format" in argv and argv[argv.index("--output-format") + 1] == "stream-json"
    assert "--verbose" in argv
    assert argv[argv.index("--model") + 1] == "sonnet"
    assert "--max-budget-usd" in argv


def script(tmp_path, body):
    p = tmp_path / "fakeclaude"
    p.write_text("#!/bin/sh\n" + body)
    p.chmod(p.stat().st_mode | stat.S_IEXEC)
    return str(p)


def test_cli_runner_streams_lines_and_returns_exit_code(tmp_path):
    out = json.dumps({"type": "result", "total_cost_usd": 0.1, "num_turns": 1})
    exe = script(tmp_path, f"echo '{out}'\n")
    lines: list[str] = []
    res = ClaudeCliRunner(exe, cwd=tmp_path).run(make_run(), lines.append, lambda: False)
    assert res.exit_code == 0 and not res.stopped
    assert lines == [out]


def test_cli_runner_reports_nonzero_exit_and_stderr(tmp_path):
    exe = script(tmp_path, "echo boom >&2\nexit 3\n")
    res = ClaudeCliRunner(exe, cwd=tmp_path).run(make_run(), lambda _l: None, lambda: False)
    assert res.exit_code == 3 and "boom" in res.stderr_tail


def test_cli_runner_stops_a_long_process(tmp_path):
    exe = script(tmp_path, "echo hi\nsleep 30\n")
    flag = {"stop": False}
    seen: list[str] = []

    def emit(line):
        seen.append(line)
        flag["stop"] = True

    t0 = time.monotonic()
    res = ClaudeCliRunner(exe, cwd=tmp_path).run(make_run(), emit, lambda: flag["stop"])
    assert res.stopped and time.monotonic() - t0 < 10


def test_cli_runner_missing_binary_is_a_clean_failure(tmp_path):
    res = ClaudeCliRunner("/nonexistent/claude", cwd=tmp_path).run(
        make_run(), lambda _l: None, lambda: False
    )
    assert res.exit_code != 0 and "not found" in res.stderr_tail.lower()


def test_fake_runner_emits_parsable_stream_ending_in_result():
    lines: list[str] = []
    res = FakeRunner(delay=0).run(make_run(), lines.append, lambda: False)
    assert res.exit_code == 0
    assert json.loads(lines[0])["subtype"] == "init"
    assert json.loads(lines[-1])["type"] == "result"


def test_fake_runner_honours_stop():
    lines: list[str] = []
    res = FakeRunner(delay=0).run(make_run(), lines.append, lambda: True)
    assert res.stopped


def test_cli_runner_kills_child_when_emit_raises(tmp_path):
    pidfile = tmp_path / "pid"
    exe = script(tmp_path, f"echo $$ > {pidfile}\necho hi\nsleep 30\n")

    def boom(_line):
        raise RuntimeError("emit failed")

    with pytest.raises(RuntimeError):
        ClaudeCliRunner(exe, cwd=tmp_path, kill_grace=1).run(make_run(), boom, lambda: False)
    pid = int(pidfile.read_text())
    time.sleep(0.3)
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


def test_cli_runner_does_not_hang_when_grandchild_keeps_stdout_open(tmp_path):
    exe = script(tmp_path, "echo hi\n(sleep 30 &)\nexit 0\n")
    t0 = time.monotonic()
    res = ClaudeCliRunner(exe, cwd=tmp_path).run(make_run(), lambda _l: None, lambda: False)
    assert res.exit_code == 0 and time.monotonic() - t0 < 10


def test_runs_load_only_the_servers_the_command_needs(tmp_path):
    servers = {n: {"command": n} for n in ("outreach-db", "research", "outbox")}
    (tmp_path / ".mcp.json").write_text(json.dumps({"mcpServers": servers}))
    argv = build_argv("claude", make_run("collect-roles"), tmp_path)
    assert argv[argv.index("--setting-sources") + 1] == "project"
    loaded = json.loads(argv[argv.index("--mcp-config") + 1])["mcpServers"]
    assert set(loaded) == {"outreach-db"} and "--strict-mcp-config" in argv
    argv = build_argv("claude", make_run("research", "stripe.com"), tmp_path)
    assert set(json.loads(argv[argv.index("--mcp-config") + 1])["mcpServers"]) == {"research"}
    assert "--strict-mcp-config" not in argv  # needs the account's RocketReach connector


def test_browser_that_will_not_open_is_a_clean_failure(tmp_path):
    def closed():
        raise RuntimeError("Chrome did not open")

    runner = ClaudeCliRunner("claude", cwd=tmp_path, ensure_browser=closed)
    res = runner.run(make_run("collect-roles"), lambda _l: None, lambda: False)
    assert res.exit_code == 1 and "Chrome did not open" in res.stderr_tail


def test_chrome_flag_only_for_commands_that_need_the_browser():
    assert "--chrome" in build_argv("claude", make_run("send", None))
    assert "--chrome" not in build_argv("claude", make_run("research", "stripe.com"))
