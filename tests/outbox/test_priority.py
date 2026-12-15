from outbox_helpers import add_person

from job_outreach.models import Company, EmailAddress, Message, Person
from job_outreach.outbox.priority import draft_priority


def _parts(repo, pid):
    m = repo.get(Message, f"{pid}:email:0")
    p = repo.get(Person, pid)
    return m, p, repo.get(Company, p.company_domain), repo.get(EmailAddress, pid)


def test_hiring_manager_ranks_above_recruiter(repo, box):
    add_person(repo, "jane")
    add_person(repo, "rick")
    repo.upsert(Person, {"linkedin_id": "rick", "contact_type": "recruiter"})
    box.create_drafts()
    jane, _ = draft_priority(*_parts(repo, "jane"))
    rick, _ = draft_priority(*_parts(repo, "rick"))
    assert jane > rick


def test_lower_rank_number_scores_higher(repo, box):
    add_person(repo, "jane")
    add_person(repo, "rick")
    repo.upsert(Person, {"linkedin_id": "jane", "rank": 1})
    repo.upsert(Person, {"linkedin_id": "rick", "rank": 6})
    box.create_drafts()
    assert draft_priority(*_parts(repo, "jane"))[0] > draft_priority(*_parts(repo, "rick"))[0]


def test_verified_address_beats_derived(repo, box):
    add_person(repo, "jane")
    add_person(repo, "rick")
    repo.upsert(EmailAddress, {"person_id": "jane", "status": "verified"})
    box.create_drafts()
    score, reasons = draft_priority(*_parts(repo, "jane"))
    assert score > draft_priority(*_parts(repo, "rick"))[0]
    assert "verified address" in reasons


def test_placeholders_push_a_draft_down(repo, box):
    add_person(repo, "jane")
    add_person(repo, "rick")
    box.create_drafts()
    box.edit("jane:email:0", body="Hi [[EDIT ME: x]]")
    score, reasons = draft_priority(*_parts(repo, "jane"))
    assert score < draft_priority(*_parts(repo, "rick"))[0]
    assert "needs edits" in reasons


def test_missing_address_is_last(repo, box):
    add_person(repo, "jane")
    box.create_drafts()
    m, p, c, _ = _parts(repo, "jane")
    assert (
        draft_priority(m, p, c, None)[0]
        < draft_priority(m, p, c, repo.get(EmailAddress, "jane"))[0]
    )


def test_outbox_screen_lists_best_draft_first(repo, box, tmp_path, settings):
    from fastapi.testclient import TestClient

    from job_outreach.outbox.settings import save_settings
    from job_outreach.runs.store import SqliteRunStore
    from job_outreach.web.app import create_app

    add_person(repo, "aaron")  # alphabetically first, but a recruiter
    repo.upsert(Person, {"linkedin_id": "aaron", "contact_type": "recruiter", "rank": 5})
    add_person(repo, "zoe")  # hiring manager, rank 1
    repo.upsert(Person, {"linkedin_id": "zoe", "rank": 1})
    box.create_drafts()
    path = tmp_path / "s.json"
    save_settings(path, settings)
    app = create_app(SqliteRunStore(":memory:"), repo=repo, outbox=box, settings_path=path)
    html = TestClient(app, base_url="http://localhost").get("/outbox?channel=email").text
    assert html.index("Zoe Doe") < html.index("Aaron Doe")
    assert "priority" in html
