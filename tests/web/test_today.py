import pytest
from fastapi.testclient import TestClient

from job_outreach.models import Company, Message, Person, Role
from job_outreach.runs.models import RunStatus
from job_outreach.runs.store import SqliteRunStore
from job_outreach.store import Repo
from job_outreach.web.app import create_app
from job_outreach.web.today import today_summary


@pytest.fixture
def repo():
    r = Repo.open(":memory:")
    yield r
    r.close()


@pytest.fixture
def store():
    return SqliteRunStore(":memory:")


def seed(repo):
    repo.upsert(Company, {"domain": "a.com", "name": "A"})
    repo.upsert(
        Company,
        {
            "domain": "b.com",
            "name": "B",
            "status": "confirmed",
            "email_pattern": "{first}.{last}",
            "pattern_source": "provider",
        },
    )
    for i, status in enumerate(["new", "new", "kept", "skipped"]):
        repo.upsert(
            Role,
            {
                "source": "jobright",
                "source_job_id": str(i),
                "company": "A",
                "company_domain": "a.com",
                "title": "SWE",
                "score": 0.5,
                "job_url": f"https://jobright.ai/jobs/info/{i}",
                "status": status,
            },
        )
    for pid, status in [("p1", "found"), ("p2", "found"), ("p3", "approved"), ("p4", "skipped")]:
        repo.upsert(
            Person,
            {
                "linkedin_id": pid,
                "full_name": "A B",
                "first": "A",
                "last": "B",
                "company_domain": "a.com",
                "title": "EM",
                "status": status,
                "contact_type": "recruiter",
                "linkedin_url": f"https://www.linkedin.com/in/{pid}",
            },
        )
    repo.upsert(Message, {"person_id": "p3", "channel": "linkedin_invite", "step": 0, "body": "hi"})


def test_counts_what_needs_attention(repo, store):
    seed(repo)
    s = today_summary(repo, None, store)
    assert s["roles_new"] == 2 and s["roles_kept"] == 1
    assert s["companies"] == 2 and s["patterns_confirmed"] == 1
    assert s["contacts_to_triage"] == 2 and s["contacts_approved"] == 1
    assert s["drafts_waiting"] == 1 and s["approved_waiting"] == 0
    assert s["last_daily"] is None


def test_todo_list_points_at_the_right_screens_in_order(repo, store):
    seed(repo)
    todo = today_summary(repo, None, store)["todo"]
    assert [t["href"] for t in todo] == ["/roles", "/contacts", "/outbox"]
    assert "2 new roles" in todo[0]["text"]


def test_empty_database_says_run_daily(repo, store):
    s = today_summary(repo, None, store)
    assert s["todo"][0]["href"] == "/#daily" or "daily" in s["todo"][0]["text"].lower()


def test_last_daily_run_is_reported(repo, store):
    run = store.create_run("daily", None, model="sonnet")
    store.claim_next()
    store.finish(run.id, RunStatus.DONE, turns=3, cost_usd=1.25, session_id=None, error=None)
    s = today_summary(repo, None, store)
    assert s["last_daily"]["status"] == "done" and s["last_daily"]["cost_usd"] == 1.25


def test_page_shows_summary_and_daily_button(repo, store):
    seed(repo)
    app = create_app(store, repo=repo, allowed_hosts={"testserver"})
    html = TestClient(app).get("/").text
    assert "2 new roles" in html and "Run daily pipeline" in html
    assert "never sends" in html.lower()


def test_page_renders_without_a_database(store):
    app = create_app(store, allowed_hosts={"testserver"})
    assert TestClient(app).get("/").status_code == 200
