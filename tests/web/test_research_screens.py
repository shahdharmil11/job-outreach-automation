import pytest
from fastapi.testclient import TestClient

from job_outreach.models import Person, Role
from job_outreach.research.record import record_contacts
from job_outreach.runs.store import SqliteRunStore
from job_outreach.store import Repo
from job_outreach.web.app import create_app


@pytest.fixture
def repo():
    r = Repo.open(":memory:")
    record_contacts(
        r,
        {"domain": "stripe.com", "name": "Stripe"},
        [
            {
                "name": "Jane Doe",
                "title": "Engineering Manager",
                "url": "https://www.linkedin.com/in/jane-doe",
                "degree": "2nd",
                "why": "runs Payments infra",
            },
            {
                "name": "Rick Recruit",
                "title": "Technical Recruiter",
                "url": "https://www.linkedin.com/in/rick",
            },
        ],
    )
    record_contacts(r, {"domain": "empty.io", "name": "Empty Co"}, [])
    return r


@pytest.fixture
def store():
    return SqliteRunStore(":memory:")


@pytest.fixture
def client(store, repo):
    app = create_app(store, repo=repo, allowed_hosts={"testserver"})
    return TestClient(app, follow_redirects=False)


def test_companies_lists_with_counts_and_research_button(client):
    html = client.get("/companies").text
    assert "Stripe" in html and "stripe.com" in html and "Empty Co" in html
    assert 'name="command" value="research"' in html
    assert 'value="stripe.com"' in html


def test_companies_empty_without_repo(store):
    c = TestClient(create_app(store, allowed_hosts={"testserver"}))
    assert c.get("/companies").status_code == 200
    assert c.get("/contacts").status_code == 200


def test_company_detail_shows_people_by_type(client):
    html = client.get("/companies/stripe.com").text
    assert "Jane Doe" in html and "Engineering Manager" in html
    assert "hiring_manager" in html and "recruiter" in html
    assert "runs Payments infra" in html
    assert "https://www.linkedin.com/in/jane-doe" in html


def test_company_detail_404(client):
    assert client.get("/companies/nope.com").status_code == 404


def test_company_detail_escapes_html(client, repo):
    repo.upsert(Person, {"linkedin_id": "jane-doe", "why": "<script>alert(1)</script>"})
    assert "<script>alert(1)" not in client.get("/companies/stripe.com").text


def test_contacts_filter_by_status_and_type(client):
    html = client.get("/contacts").text
    assert "Jane Doe" in html and "Rick Recruit" in html
    html = client.get("/contacts?type=recruiter").text
    assert "Rick Recruit" in html and "Jane Doe" not in html
    assert "Jane Doe" not in client.get("/contacts?status=approved").text


def test_contacts_bad_filter_is_400(client):
    assert client.get("/contacts?type=bogus").status_code == 400


def test_approve_and_skip_update_status(client, repo):
    r = client.post("/contacts/jane-doe/status", data={"status": "approved"})
    assert r.status_code == 303 and r.headers["location"] == "/contacts"
    assert repo.get(Person, "jane-doe").status.value == "approved"
    client.post("/contacts/jane-doe/status", data={"status": "skipped"})
    assert repo.get(Person, "jane-doe").status.value == "skipped"


def test_status_post_validates(client):
    assert client.post("/contacts/jane-doe/status", data={"status": "sent"}).status_code == 400
    assert client.post("/contacts/ghost/status", data={"status": "approved"}).status_code == 404


def test_research_button_post_enqueues_run(client, store):
    r = client.post("/runs", data={"command": "research", "arg": "stripe.com"})
    assert r.status_code == 303 and store.get_run(1).command == "research"


def test_company_with_roles_but_no_research_has_a_page_with_the_button(client, repo):
    repo.upsert(Role, {"source": "jobright", "source_job_id": "1", "company": "Acme",
                       "company_domain": "acme.com", "title": "FDE", "match": 80,
                       "job_url": "https://jobright.ai/jobs/info/1"})  # fmt: skip
    html = client.get("/companies/acme.com").text
    assert "Acme" in html and "FDE" in html and "Research company" in html
