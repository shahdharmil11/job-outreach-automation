"""AgentRunner port and its adapters: `claude -p` (real) and a scripted fake."""

from __future__ import annotations

import json
import os
import queue
import signal
import subprocess
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from .commands import build_prompt, get_command
from .models import Run


@dataclass(frozen=True)
class RunResult:
    exit_code: int
    stopped: bool = False
    stderr_tail: str = ""


class AgentRunner(Protocol):
    def run(
        self, run: Run, emit: Callable[[str], None], should_stop: Callable[[], bool]
    ) -> RunResult: ...


def mcp_config(root: Path, names: tuple[str, ...]) -> str:
    """The `.mcp.json` entries a command needs, as inline JSON for --mcp-config."""
    path = root / ".mcp.json"
    known = json.loads(path.read_text())["mcpServers"] if path.is_file() else {}
    return json.dumps({"mcpServers": {n: known[n] for n in names if n in known}})


def build_argv(claude_bin: str, run: Run, root: Path = Path(".")) -> list[str]:
    spec = get_command(run.command)
    argv = [
        claude_bin, "-p", build_prompt(run.command, run.arg),
        "--output-format", "stream-json", "--verbose",
        "--model", run.model,
        "--max-budget-usd", str(spec.max_budget_usd),
        # Only this repo's commands, skills and hooks. Dharmil's personal plugins add ~60 MCP
        # servers and ~480 tools, which made even an empty run cost $0.27.
        "--setting-sources", "project",
        "--mcp-config", mcp_config(root, spec.mcp_servers),
    ]  # fmt: skip
    if not spec.connectors:
        argv.append("--strict-mcp-config")
    if spec.chrome:
        argv.append("--chrome")
    if spec.builtin_tools is not None:
        argv += ["--tools", ",".join(spec.builtin_tools)]
    if spec.allowed_tools:
        argv += ["--allowedTools", *spec.allowed_tools]
    if spec.disallowed_tools:
        argv += ["--disallowedTools", *spec.disallowed_tools]
    return argv


def build_env(run: Run) -> dict[str, str]:
    """Environment for `claude`: hooks read OUTREACH_COMMAND to know which command is running."""
    return {**os.environ, "OUTREACH_COMMAND": run.command}


class ClaudeCliRunner:
    """Runs the claude CLI under the user's own login. Never uses a shell."""

    def __init__(
        self,
        claude_bin: str,
        cwd: str | Path,
        kill_grace: float = 5.0,
        ensure_browser: Callable[[], object] | None = None,
    ) -> None:
        self.claude_bin, self.cwd, self.kill_grace = claude_bin, str(cwd), kill_grace
        self.ensure_browser = ensure_browser

    def run(
        self, run: Run, emit: Callable[[str], None], should_stop: Callable[[], bool]
    ) -> RunResult:
        if self.ensure_browser and get_command(run.command).browser:
            try:
                self.ensure_browser()
            except RuntimeError as exc:
                return RunResult(exit_code=1, stderr_tail=str(exc))
        try:
            proc = subprocess.Popen(
                build_argv(self.claude_bin, run, Path(self.cwd)), cwd=self.cwd, env=build_env(run),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1,
                encoding="utf-8", errors="replace",
                start_new_session=True,  # own process group so Stop reaches MCP/Bash children
            )  # fmt: skip
        except FileNotFoundError:
            return RunResult(exit_code=127, stderr_tail=f"{self.claude_bin}: command not found")

        lines: queue.Queue[str | None] = queue.Queue()
        stderr_buf: list[str] = []

        def pump_out() -> None:
            try:
                assert proc.stdout is not None
                for line in proc.stdout:
                    lines.put(line)
            finally:
                lines.put(None)

        def pump_err() -> None:
            assert proc.stderr is not None
            for line in proc.stderr:
                stderr_buf.append(line)
                del stderr_buf[:-20]

        threads = [threading.Thread(target=f, daemon=True) for f in (pump_out, pump_err)]
        for t in threads:
            t.start()

        stopped = False
        try:
            exited_empty_since: float | None = None
            while True:
                try:
                    item = lines.get(timeout=0.2)
                except queue.Empty:
                    item = ""
                    # claude exited but a grandchild keeps stdout open: don't wait forever
                    if proc.poll() is not None:
                        exited_empty_since = exited_empty_since or time.monotonic()
                        if time.monotonic() - exited_empty_since > 1.0:
                            break
                else:
                    exited_empty_since = None
                if item is None:
                    break
                if item:
                    emit(item.rstrip("\n"))
                if not stopped and should_stop():
                    stopped = True
                    self._kill_group(proc)
                    self._drain(lines, emit)  # keep the cost/result line if it was already sent
                    break
        finally:
            if proc.poll() is None:
                self._kill_group(proc)
        code = proc.wait()
        for t in threads:
            t.join(timeout=1)
        return RunResult(exit_code=code, stopped=stopped, stderr_tail="".join(stderr_buf).strip())

    def _kill_group(self, proc: subprocess.Popen) -> None:
        self._signal(proc, signal.SIGTERM)
        deadline = time.monotonic() + self.kill_grace
        while proc.poll() is None and time.monotonic() < deadline:
            time.sleep(0.05)
        if proc.poll() is None:
            self._signal(proc, signal.SIGKILL)

    @staticmethod
    def _signal(proc: subprocess.Popen, sig: int) -> None:
        try:
            os.killpg(proc.pid, sig)
        except (ProcessLookupError, PermissionError):
            pass

    @staticmethod
    def _drain(lines: queue.Queue, emit: Callable[[str], None]) -> None:
        while True:
            try:
                item = lines.get(timeout=0.3)
            except queue.Empty:
                return
            if item is None:
                return
            if item.strip():
                emit(item.rstrip("\n"))


class FakeRunner:
    """Scripted agent for demos and tests: emits a realistic stream-json session, no usage cost."""

    def __init__(self, delay: float = 0.4) -> None:
        self.delay = delay

    def run(
        self, run: Run, emit: Callable[[str], None], should_stop: Callable[[], bool]
    ) -> RunResult:
        script = [
            {"type": "system", "subtype": "init", "session_id": f"fake-{run.id}", "model": "fake"},
            {"type": "assistant", "message": {"content": [
                {"type": "text", "text": f"Starting {run.prompt} (fake run, no usage)."}]}},
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "name": "outreach-db.list_roles", "input": {"s": "new"}}]}},
            {"type": "user", "message": {"content": [
                {"type": "tool_result", "content": "0 roles found"}]}},
            {"type": "assistant", "message": {"content": [
                {"type": "text", "text": "Nothing to do. Finished."}]}},
            {"type": "result", "subtype": "success", "is_error": False, "result": "ok",
             "total_cost_usd": 0.0, "num_turns": 2, "session_id": f"fake-{run.id}"},
        ]  # fmt: skip
        for obj in script:
            if should_stop():
                return RunResult(exit_code=-15, stopped=True)
            emit(json.dumps(obj))
            if self.delay:
                time.sleep(self.delay)
        return RunResult(exit_code=0)
