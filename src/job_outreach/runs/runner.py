"""AgentRunner port and its adapters: `claude -p` (real) and a scripted fake."""

from __future__ import annotations

import json
import queue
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


def build_argv(claude_bin: str, run: Run) -> list[str]:
    spec = get_command(run.command)
    argv = [
        claude_bin, "-p", build_prompt(run.command, run.arg),
        "--output-format", "stream-json", "--verbose",
        "--model", run.model,
        "--max-budget-usd", str(spec.max_budget_usd),
    ]  # fmt: skip
    if spec.allowed_tools:
        argv += ["--allowedTools", *spec.allowed_tools]
    return argv


class ClaudeCliRunner:
    """Runs the claude CLI under the user's own login. Never uses a shell."""

    def __init__(self, claude_bin: str, cwd: str | Path, kill_grace: float = 5.0) -> None:
        self.claude_bin, self.cwd, self.kill_grace = claude_bin, str(cwd), kill_grace

    def run(
        self, run: Run, emit: Callable[[str], None], should_stop: Callable[[], bool]
    ) -> RunResult:
        try:
            proc = subprocess.Popen(
                build_argv(self.claude_bin, run), cwd=self.cwd, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1,
            )  # fmt: skip
        except FileNotFoundError:
            return RunResult(exit_code=127, stderr_tail=f"{self.claude_bin}: command not found")

        lines: queue.Queue[str | None] = queue.Queue()
        stderr_buf: list[str] = []

        def pump_out() -> None:
            assert proc.stdout is not None
            for line in proc.stdout:
                lines.put(line)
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
        while True:
            try:
                item = lines.get(timeout=0.2)
            except queue.Empty:
                item = ""
            if item is None:
                break
            if item:
                emit(item.rstrip("\n"))
            if not stopped and should_stop():
                stopped = True
                proc.terminate()
                deadline = time.monotonic() + self.kill_grace
                while proc.poll() is None and time.monotonic() < deadline:
                    time.sleep(0.05)
                if proc.poll() is None:
                    proc.kill()
                break
        code = proc.wait()
        for t in threads:
            t.join(timeout=1)
        return RunResult(exit_code=code, stopped=stopped, stderr_tail="".join(stderr_buf).strip())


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
