import json

import pytest

from job_outreach.runs.models import RunStatus
from job_outreach.runs.runner import FakeRunner, RunResult
from job_outreach.runs.store import SqliteRunStore
from job_outreach.runs.worker import RunWorker


@pytest.fixture
def store():
    return SqliteRunStore(":memory:")


def test_process_next_returns_false_when_idle(store):
    assert RunWorker(store, FakeRunner(delay=0)).process_next() is False


def test_successful_run_stores_events_and_outcome(store, tmp_path):
    run = store.create_run("daily", None, model="sonnet")
    assert RunWorker(store, FakeRunner(delay=0), log_dir=tmp_path).process_next() is True
    got = store.get_run(run.id)
    assert got.status is RunStatus.DONE
    assert got.cost_usd is not None and got.turns
    kinds = [e.kind for e in store.events_after(run.id, 0)]
    assert kinds[0] == "init" and kinds[-1] == "result"
    assert (tmp_path / f"{run.id}.jsonl").exists()
    assert got.session_id


def test_error_result_marks_failed(store):
    class Bad:
        def run(self, run, emit, should_stop):
            emit(json.dumps({"type": "result", "is_error": True, "result": "nope",
                             "total_cost_usd": 0.2, "num_turns": 2}))  # fmt: skip
            return RunResult(exit_code=0)

    run = store.create_run("daily", None, model="sonnet")
    RunWorker(store, Bad()).process_next()
    got = store.get_run(run.id)
    assert got.status is RunStatus.FAILED and got.error == "nope" and got.cost_usd == 0.2


def test_nonzero_exit_without_result_fails_with_stderr(store):
    class Crash:
        def run(self, run, emit, should_stop):
            return RunResult(exit_code=2, stderr_tail="kaboom")

    run = store.create_run("daily", None, model="sonnet")
    RunWorker(store, Crash()).process_next()
    got = store.get_run(run.id)
    assert got.status is RunStatus.FAILED and "kaboom" in got.error


def test_runner_exception_fails_the_run_not_the_worker(store):
    class Raises:
        def run(self, run, emit, should_stop):
            raise RuntimeError("bug")

    run = store.create_run("daily", None, model="sonnet")
    RunWorker(store, Raises()).process_next()
    assert store.get_run(run.id).status is RunStatus.FAILED


def test_stop_request_marks_stopped(store):
    run = store.create_run("daily", None, model="sonnet")

    class Stoppable:
        def run(self, run, emit, should_stop):
            store.request_stop(run.id)
            assert should_stop()
            return RunResult(exit_code=-15, stopped=True)

    RunWorker(store, Stoppable()).process_next()
    assert store.get_run(run.id).status is RunStatus.STOPPED


def test_runs_execute_one_at_a_time_in_order(store):
    a = store.create_run("daily", None, model="sonnet")
    b = store.create_run("send", None, model="sonnet")
    w = RunWorker(store, FakeRunner(delay=0))
    w.process_next()
    assert store.get_run(a.id).status is RunStatus.DONE
    assert store.get_run(b.id).status is RunStatus.QUEUED


def test_malformed_stream_line_does_not_fail_the_run(store):
    class Weird:
        def run(self, run, emit, should_stop):
            emit(json.dumps({"type": "assistant", "message": None}))
            emit(json.dumps({"type": "result", "total_cost_usd": 0.3, "num_turns": 1}))
            return RunResult(exit_code=0)

    run = store.create_run("daily", None, model="sonnet")
    RunWorker(store, Weird()).process_next()
    assert store.get_run(run.id).status is RunStatus.DONE


def test_worker_shutdown_signals_running_run_to_stop(store):
    run = store.create_run("daily", None, model="sonnet")
    w = RunWorker(store, FakeRunner(delay=0))

    class Watcher:
        def run(self, run, emit, should_stop):
            w._stop.set()  # simulate shutdown arriving mid-run
            return RunResult(exit_code=-15, stopped=should_stop())

    w.runner = Watcher()
    w.process_next()
    assert store.get_run(run.id).status is RunStatus.STOPPED
