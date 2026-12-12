"""One worker, one run at a time: two runs must never drive the user's Chrome together."""

from __future__ import annotations

import threading
from pathlib import Path

from .events import RunEvent, parse_line
from .models import Run, RunStatus
from .runner import AgentRunner, RunResult
from .store import RunStore


class RunWorker:
    def __init__(
        self,
        store: RunStore,
        runner: AgentRunner,
        log_dir: Path | None = None,
        poll_interval: float = 0.5,
    ) -> None:
        self.store, self.runner, self.log_dir, self.poll_interval = (
            store, runner, log_dir, poll_interval,
        )  # fmt: skip
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def process_next(self) -> bool:
        run = self.store.claim_next()
        if run is None:
            return False
        self._execute(run)
        return True

    def _execute(self, run: Run) -> None:
        outcome: dict = {}
        log_file = None
        if self.log_dir is not None:
            self.log_dir.mkdir(parents=True, exist_ok=True)
            path = self.log_dir / f"{run.id}.jsonl"
            log_file = path.open("a", encoding="utf-8")
            self.store.set_log_path(run.id, str(path))

        def emit(line: str) -> None:
            if log_file:
                log_file.write(line + "\n")
                log_file.flush()
            try:
                events = parse_line(line)
            except Exception:  # one odd line must not fail (or orphan) the whole run
                events = [RunEvent("raw", line[:300])]
            for ev in events:
                self.store.append_event(run.id, ev)
                if ev.kind == "init":
                    outcome["session_id"] = ev.data.get("session_id")
                elif ev.kind == "result":
                    outcome.update(ev.data, result_text=ev.summary, has_result=True)

        try:
            result = self.runner.run(
                run, emit, lambda: self._stop.is_set() or self.store.stop_requested(run.id)
            )
        except Exception as exc:  # a runner bug must not kill the worker thread
            result = RunResult(exit_code=1, stderr_tail=f"runner crashed: {exc!r}")
        finally:
            if log_file:
                log_file.close()

        status, error = self._classify(result, outcome)
        self.store.finish(
            run.id,
            status,
            turns=outcome.get("turns"),
            cost_usd=outcome.get("cost_usd"),
            session_id=outcome.get("session_id"),
            error=error,
        )

    @staticmethod
    def _classify(result: RunResult, outcome: dict) -> tuple[RunStatus, str | None]:
        if result.stopped:
            return RunStatus.STOPPED, None
        if outcome.get("has_result"):
            if outcome.get("is_error"):
                return RunStatus.FAILED, outcome.get("result_text") or "claude reported an error"
            return RunStatus.DONE, None
        if result.exit_code != 0:
            return RunStatus.FAILED, result.stderr_tail or f"exit code {result.exit_code}"
        return RunStatus.FAILED, "claude exited without a result"

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self.store.fail_stale_running()
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="run-worker", daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        while not self._stop.is_set():
            if not self.process_next():
                self._stop.wait(self.poll_interval)

    def shutdown(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=10)
