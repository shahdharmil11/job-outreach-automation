import pytest
from fastapi.testclient import TestClient

from job_outreach.models import Role
from job_outreach.runs.store import SqliteRunStore
from job_outreach.store import Repo
from job_outreach.web.app import create_app


def add(repo, n, **kw):
    data = {
        "source": "jobright",
        "source_job_id": f"id{n:04d}xx",
        "company": f"Company{n}",
        "company_domain": f"company{n}.com",
        "title": f"Engineer {n}",
        "job_url": f"https://jobright.ai/jobs/info/id{n:04d}xx",
        "score": 0.5,
        "score_reason": f"reason {n}",
    }
    data.update(kw)
    return repo.upsert(Role, data)


@pytest.fixture
def repo():
    return Repo.open()


@pytest.fixture
def store():
    return SqliteRunStore(":memory:")


@pytest.fixture
def client(store, repo):
    app = create_app(store, repo=repo, allowed_hosts={"testserver"})
    return TestClient(app, follow_redirects=False)


def test_renders_without_repo():
    c = TestClient(create_app(SqliteRunStore(":memory:"), allowed_hosts={"testserver"}))
    assert c.get("/roles").status_code == 200


def test_empty_state_offers_collect_button(client):
    html = client.get("/roles").text
    assert "No roles yet" in html
    assert 'name="command" value="collect-roles"' in html


def test_lists_new_roles_by_score_with_reason(client, repo):
    add(repo, 1, score=0.3)
    add(repo, 2, score=0.9, liked=True)
    html = client.get("/roles").text
    assert html.index("Engineer 2") < html.index("Engineer 1")
    assert "reason 2" in html and "liked" in html.lower()
    assert "company2.com" in html


def test_status_tabs_filter(client, repo):
    add(repo, 1)
    add(repo, 2, status="kept")
    add(repo, 3, status="skipped")
    assert "Engineer 1" in client.get("/roles").text
    assert "Engineer 2" not in client.get("/roles").text
    assert "Engineer 2" in client.get("/roles?status=kept").text
    assert "Engineer 3" in client.get("/roles?status=skipped").text
    everything = client.get("/roles?status=all").text
    assert all(f"Engineer {i}" in everything for i in (1, 2, 3))


def test_liked_filter(client, repo):
    add(repo, 1)
    add(repo, 2, liked=True)
    html = client.get("/roles?liked=1").text
    assert "Engineer 2" in html and "Engineer 1" not in html


def test_unknown_status_filter_falls_back_to_new(client, repo):
    add(repo, 1)
    assert "Engineer 1" in client.get("/roles?status=bogus").text


def test_keep_and_skip_update_status_and_redirect_to_same_tab(client, repo):
    add(repo, 1)
    r = client.post("/roles/status", data={"key": "jobright:id0001xx", "status": "kept"})
    assert r.status_code == 303 and r.headers["location"] == "/roles"
    assert repo.get(Role, "jobright:id0001xx").status == "kept"
    r = client.post(
        "/roles/status", data={"key": "jobright:id0001xx", "status": "skipped", "view": "kept"}
    )
    assert r.headers["location"] == "/roles?status=kept"
    assert repo.get(Role, "jobright:id0001xx").status == "skipped"


def test_status_change_keeps_score_and_liked(client, repo):
    add(repo, 1, liked=True, score=0.77)
    client.post("/roles/status", data={"key": "jobright:id0001xx", "status": "kept"})
    r = repo.get(Role, "jobright:id0001xx")
    assert (r.liked, r.score, r.status) == (True, 0.77, "kept")


def test_status_rejects_bad_input(client, repo):
    add(repo, 1)
    assert (
        client.post("/roles/status", data={"key": "jobright:nope", "status": "kept"}).status_code
        == 404
    )
    assert (
        client.post(
            "/roles/status", data={"key": "jobright:id0001xx", "status": "applied"}
        ).status_code
        == 400
    )
    assert (
        client.post("/roles/status", data={"key": "jobright:id0001xx", "status": "x"}).status_code
        == 400
    )
    assert repo.get(Role, "jobright:id0001xx").status == "new"


def test_status_post_without_repo_is_503():
    c = TestClient(create_app(SqliteRunStore(":memory:"), allowed_hosts={"testserver"}))
    assert c.post("/roles/status", data={"key": "a:b", "status": "kept"}).status_code == 503


def test_titles_are_escaped(client, repo):
    add(repo, 1, title="<script>alert(1)</script>")
    html = client.get("/roles").text
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html


def test_cross_origin_status_post_refused(client, repo):
    add(repo, 1)
    r = client.post(
        "/roles/status",
        data={"key": "jobright:id0001xx", "status": "kept"},
        headers={"origin": "http://evil.example"},
    )
    assert r.status_code == 403
