import pytest

from job_outreach.runs.events import RunEvent
from job_outreach.runs.models import RunStatus
from job_outreach.runs.store import SqliteRunStore


@pytest.fixture
def store():
    return SqliteRunStore(":memory:")


def test_create_and_get(store):
    run = store.create_run("research", "stripe.com", model="sonnet")
    assert run.id > 0 and run.status is RunStatus.QUEUED
    got = store.get_run(run.id)
    assert got.command == "research" and got.arg == "stripe.com"
    assert store.get_run(999) is None


def test_claim_next_is_fifo_and_marks_running(store):
    a = store.create_run("daily", None, model="sonnet")
    b = store.create_run("send", None, model="sonnet")
    first = store.claim_next()
    assert first.id == a.id and first.status is RunStatus.RUNNING and first.started_at
    assert store.claim_next().id == b.id
    assert store.claim_next() is None


def test_events_are_ordered_and_paged_by_id(store):
    run = store.create_run("daily", None, model="sonnet")
    i1 = store.append_event(run.id, RunEvent("text", "one"))
    i2 = store.append_event(run.id, RunEvent("tool_use", "two", {"k": 1}))
    evs = store.events_after(run.id, 0)
    assert [e.id for e in evs] == [i1, i2]
    assert evs[1].data == {"k": 1}
    assert [e.summary for e in store.events_after(run.id, i1)] == ["two"]


def test_finish_records_outcome(store):
    run = store.create_run("daily", None, model="sonnet")
    store.claim_next()
    store.finish(run.id, RunStatus.DONE, turns=3, cost_usd=0.5, session_id="s", error=None)
    got = store.get_run(run.id)
    assert got.status is RunStatus.DONE and got.turns == 3 and got.cost_usd == 0.5
    assert got.ended_at and got.session_id == "s"


def test_stop_queued_run_stops_immediately(store):
    run = store.create_run("daily", None, model="sonnet")
    store.request_stop(run.id)
    assert store.get_run(run.id).status is RunStatus.STOPPED
    assert store.claim_next() is None


def test_stop_running_run_sets_flag_only(store):
    run = store.create_run("daily", None, model="sonnet")
    store.claim_next()
    store.request_stop(run.id)
    assert store.get_run(run.id).status is RunStatus.RUNNING
    assert store.stop_requested(run.id) is True


def test_fail_stale_running_on_startup(store):
    run = store.create_run("daily", None, model="sonnet")
    store.claim_next()
    assert store.fail_stale_running() == 1
    got = store.get_run(run.id)
    assert got.status is RunStatus.FAILED and "restart" in got.error


def test_list_runs_newest_first_and_cost_today(store):
    a = store.create_run("daily", None, model="sonnet")
    b = store.create_run("send", None, model="sonnet")
    store.claim_next()
    store.finish(a.id, RunStatus.DONE, turns=1, cost_usd=1.25, session_id=None, error=None)
    assert [r.id for r in store.list_runs()] == [b.id, a.id]
    assert store.cost_today() == 1.25


def test_has_active(store):
    assert store.has_active("daily") is False
    store.create_run("daily", None, model="sonnet")
    assert store.has_active("daily") is True


def test_create_run_if_inactive_dedupes(store):
    a = store.create_run_if_inactive("daily", None, model="sonnet")
    b = store.create_run_if_inactive("daily", None, model="sonnet")
    c = store.create_run_if_inactive("research", "x.com", model="sonnet")
    assert a.id == b.id and c.id != a.id
    store.claim_next()
    store.finish(a.id, RunStatus.DONE, turns=1, cost_usd=0, session_id=None, error=None)
    assert store.create_run_if_inactive("daily", None, model="sonnet").id != a.id
