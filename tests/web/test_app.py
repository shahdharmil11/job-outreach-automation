import json

import pytest
from fastapi.testclient import TestClient

from job_outreach.runs.events import RunEvent
from job_outreach.runs.models import RunStatus
from job_outreach.runs.store import SqliteRunStore
from job_outreach.web.app import create_app


@pytest.fixture
def store():
    return SqliteRunStore(":memory:")


@pytest.fixture
def client(store):
    app = create_app(store, allowed_hosts={"testserver", "localhost"})
    return TestClient(app, follow_redirects=False)


@pytest.mark.parametrize(
    "path", ["/", "/runs", "/roles", "/companies", "/contacts", "/outbox", "/settings", "/healthz"]
)
def test_pages_render(client, path):
    assert client.get(path).status_code == 200


def test_nav_lists_all_screens(client):
    html = client.get("/").text
    for label in ["Today", "Roles", "Companies", "Contacts", "Outbox", "Runs", "Settings"]:
        assert label in html


def test_post_runs_enqueues_and_redirects(client, store):
    r = client.post("/runs", data={"command": "research", "arg": "stripe.com"})
    assert r.status_code == 303 and r.headers["location"] == "/runs/1"
    run = store.get_run(1)
    assert (run.command, run.arg, run.status) == ("research", "stripe.com", RunStatus.QUEUED)


def test_post_runs_rejects_bad_command_and_arg(client, store):
    assert client.post("/runs", data={"command": "rm"}).status_code == 400
    assert client.post("/runs", data={"command": "research", "arg": "a; b"}).status_code == 400
    assert store.list_runs() == []


def test_double_click_does_not_queue_duplicate_active_run(client, store):
    client.post("/runs", data={"command": "daily"})
    r = client.post("/runs", data={"command": "daily"})
    assert r.status_code == 303 and len(store.list_runs()) == 1


def test_runs_list_and_detail_show_run(client, store):
    store.create_run("daily", None, model="sonnet")
    assert "/daily" in client.get("/runs").text
    assert "/daily" in client.get("/runs/1").text
    assert client.get("/runs/99").status_code == 404


def test_stop_endpoint(client, store):
    store.create_run("daily", None, model="sonnet")
    r = client.post("/runs/1/stop")
    assert r.status_code == 303
    assert store.get_run(1).status is RunStatus.STOPPED


def test_sse_streams_events_then_done_for_finished_run(client, store):
    run = store.create_run("daily", None, model="sonnet")
    store.claim_next()
    store.append_event(run.id, RunEvent("text", "hello <b>"))
    store.finish(run.id, RunStatus.DONE, turns=1, cost_usd=0.1, session_id=None, error=None)
    r = client.get(f"/runs/{run.id}/events")
    assert r.headers["content-type"].startswith("text/event-stream")
    assert "event: run-event" in r.text and "hello &lt;b&gt;" in r.text
    assert "event: done" in r.text


def test_sse_resumes_after_last_event_id(client, store):
    run = store.create_run("daily", None, model="sonnet")
    store.claim_next()
    store.append_event(run.id, RunEvent("text", "first"))
    last = store.append_event(run.id, RunEvent("text", "second"))
    store.finish(run.id, RunStatus.DONE, turns=1, cost_usd=0.1, session_id=None, error=None)
    r = client.get(f"/runs/{run.id}/events", headers={"Last-Event-ID": str(last - 1)})
    assert "second" in r.text and "first" not in r.text


def test_today_shows_spend_against_budget(client, store):
    run = store.create_run("daily", None, model="sonnet")
    store.claim_next()
    store.finish(run.id, RunStatus.DONE, turns=1, cost_usd=2.5, session_id=None, error=None)
    html = client.get("/").text
    assert "2.50" in html and "75" in html


def test_foreign_host_header_rejected(client):
    assert client.get("/", headers={"host": "evil.example.com"}).status_code == 400


def test_cross_origin_post_rejected(client, store):
    r = client.post(
        "/runs", data={"command": "daily"}, headers={"origin": "https://evil.example.com"}
    )
    assert r.status_code == 403 and store.list_runs() == []


def test_same_origin_post_allowed(client):
    r = client.post("/runs", data={"command": "daily"}, headers={"origin": "http://testserver"})
    assert r.status_code == 303


def test_json_event_payload_is_valid_in_sse(client, store):
    run = store.create_run("daily", None, model="sonnet")
    store.claim_next()
    store.append_event(run.id, RunEvent("tool_use", "t", {"a": 1}))
    store.finish(run.id, RunStatus.DONE, turns=1, cost_usd=0, session_id=None, error=None)
    text = client.get(f"/runs/{run.id}/events").text
    data_line = next(ln for ln in text.splitlines() if ln.startswith("data: {"))
    assert json.loads(data_line[6:])["kind"] == "tool_use"


def test_testserver_host_not_allowed_by_default(store):
    c = TestClient(create_app(store))
    assert c.get("/").status_code == 400
    assert c.get("/", headers={"host": "localhost:8000"}).status_code == 200


def test_demo_mode_says_so_on_every_screen():
    def today(**kw):
        app = create_app(SqliteRunStore(":memory:"), allowed_hosts={"testserver"}, **kw)
        return TestClient(app).get("/").text

    assert "Demo mode" in today(demo=True) and "Demo mode" not in today()
