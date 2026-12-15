import pytest
from fastapi.testclient import TestClient
from outbox_helpers import add_person

from job_outreach.models import Message, MessageStatus
from job_outreach.outbox.settings import from_json, save_settings
from job_outreach.runs.store import SqliteRunStore
from job_outreach.web.app import create_app


@pytest.fixture
def client(repo, box, tmp_path, settings):
    path = tmp_path / "settings.json"
    save_settings(path, settings)
    app = create_app(SqliteRunStore(":memory:"), repo=repo, outbox=box, settings_path=path)
    return TestClient(app, base_url="http://localhost", follow_redirects=False)


def post(client, url, **data):
    return client.post(url, data=data)


def test_outbox_screen_lists_drafts_with_person_company_and_sender(client, repo, box):
    add_person(repo)
    box.create_drafts()
    html = client.get("/outbox").text
    assert "Jane Doe" in html and "stripe.com" in html and "jane.doe@stripe.com" in html
    assert "draft" in html and "an engineering role at Stripe" in html


def test_create_drafts_button(client, repo):
    add_person(repo)
    r = post(client, "/outbox/drafts")
    assert r.status_code == 303
    assert repo.get(Message, "jane:email:0") is not None


def test_approve_edit_unapprove_stop_flow(client, repo, box):
    add_person(repo)
    box.create_drafts()
    key = "jane:email:0"
    post(client, "/outbox/edit", key=key, subject="New subject", body="New body")
    assert repo.get(Message, key).subject == "New subject"
    post(client, "/outbox/approve", key=key)
    assert repo.get(Message, key).status is MessageStatus.APPROVED
    post(client, "/outbox/unapprove", key=key)
    assert repo.get(Message, key).status is MessageStatus.DRAFT
    post(client, "/outbox/stop", key=key)
    assert repo.get(Message, key).status is MessageStatus.STOPPED


def test_refusals_show_up_as_a_message_not_a_crash(client, repo, box):
    add_person(repo)
    box.create_drafts()
    box.edit("jane:email:0", body="Hi [[EDIT ME: x]]")
    r = post(client, "/outbox/approve", key="jane:email:0")
    assert r.status_code == 303
    page = client.get(r.headers["location"]).text
    assert "replace it first" in page
    assert repo.get(Message, "jane:email:0").status is MessageStatus.DRAFT


def test_send_one_and_send_all(client, repo, box, mail):
    for p in ("jane", "rick"):
        add_person(repo, p)
    box.create_drafts()
    for p in ("jane", "rick"):
        box.approve(f"{p}:email:0")
    post(client, "/outbox/send", key="jane:email:0")
    assert len(mail.sent) == 1
    post(client, "/outbox/send-all")
    assert len(mail.sent) == 2
    assert "Last batch: 1 sent" in client.get("/outbox").text


def test_send_needs_post_and_same_origin(client):
    assert client.get("/outbox/send").status_code in (404, 405)
    r = client.post("/outbox/send-all", headers={"origin": "http://evil.example"})
    assert r.status_code == 403


def test_unfinished_send_is_flagged_and_resolvable(client, repo, box, mail):
    add_person(repo)
    box.create_drafts()
    box.approve("jane:email:0")
    mail.fail_next = TimeoutError("x")
    post(client, "/outbox/send", key="jane:email:0")
    assert "unknown outcome" in client.get("/outbox").text.lower()
    post(client, "/outbox/resolve", key="jane:email:0", was_sent="no")
    assert box.unfinished_sends() == []


def test_linkedin_rows_say_he_sends_them_himself(client, repo, box):
    add_person(repo, email=False)
    box.create_drafts()
    box.approve("jane:linkedin_invite:0")
    html = client.get("/outbox").text
    assert "you send this one yourself" in html and "/companies/stripe.com" in html


def test_company_page_note_can_be_edited_and_recorded_as_sent(client, repo, box):
    add_person(repo, email=False)
    box.create_drafts()
    key = "jane:linkedin_invite:0"
    html = client.get("/companies/stripe.com").text
    assert "Copy note" in html and "I sent it" in html and "Hi Jane" in html
    r = post(client, "/outbox/linkedin", key=key, body="Hi Jane,\r\nnew words", do="save")
    assert r.headers["location"].startswith("/companies/stripe.com?notice=")
    assert repo.get(Message, key).status is MessageStatus.DRAFT
    post(client, "/outbox/linkedin", key=key, body="Hi Jane, final words", do="sent")
    sent = repo.get(Message, key)
    assert sent.status is MessageStatus.SENT and sent.body == "Hi Jane, final words"
    again = post(client, "/outbox/linkedin", key=key, body="x", do="sent")
    assert "error=" in again.headers["location"]
    assert "I sent it" not in client.get("/companies/stripe.com").text


def test_note_buttons_refuse_placeholders_long_notes_and_email(client, repo, box):
    add_person(repo)
    box.create_drafts()
    key = "jane:linkedin_invite:0"
    for body in ("Hi [[EDIT ME]]", "x" * 301):
        r = post(client, "/outbox/linkedin", key=key, body=body, do="sent")
        assert "error=" in r.headers["location"]
        assert repo.get(Message, key).status is MessageStatus.DRAFT
    r = post(client, "/outbox/linkedin", key="jane:email:0", body="x", do="sent")
    assert "error=" in r.headers["location"]
    assert (
        post(client, "/outbox/linkedin", key="ghost:email:0", body="x", do="sent").status_code
        == 404
    )


def test_filter_by_status(client, repo, box):
    add_person(repo)
    box.create_drafts()
    box.approve("jane:email:0")
    html = client.get("/outbox?status=approved").text
    assert "jane.doe@stripe.com" in html
    assert "jane:linkedin_invite:0" not in html


def test_bad_filter_is_400(client):
    assert client.get("/outbox?status=nope").status_code == 400


# --- settings ------------------------------------------------------------------------------------


def test_settings_screen_shows_setup_checklist(client):
    html = client.get("/settings").text
    assert "Resume" in html and "Gmail token" in html and "a@gmail.com" in html


def test_settings_save_validates(client, tmp_path):
    bad = post(client, "/settings", settings_json="{not json")
    assert bad.status_code == 400 and "not valid JSON" in bad.text
    ok = post(client, "/settings", settings_json='{"linkedin_daily_cap": 9}')
    assert ok.status_code == 303
    assert from_json((tmp_path / "settings.json").read_text()).linkedin_daily_cap == 9
