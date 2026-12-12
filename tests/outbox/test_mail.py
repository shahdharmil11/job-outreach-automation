import base64
import json
from email import message_from_bytes, policy

import httpx
import pytest

from job_outreach.models import ValidationError
from job_outreach.outbox.gmail import FakeMailClient, GmailClient
from job_outreach.outbox.mime import build_email


def parse(raw: bytes):
    return message_from_bytes(raw, policy=policy.default)


@pytest.fixture
def pdf(tmp_path):
    p = tmp_path / "resume.pdf"
    p.write_bytes(b"%PDF-1.4 fake")
    return p


def test_build_email_attaches_the_resume(pdf):
    raw = build_email(
        sender="Dharmil <a@gmail.com>", to="jane@stripe.com", subject="Hello", body="Hi\n", pdf=pdf
    )
    m = parse(raw)
    assert m["To"] == "jane@stripe.com" and m["Subject"] == "Hello"
    names = [p.get_filename() for p in m.iter_attachments()]
    assert names == ["resume.pdf"]
    assert m.get_body(("plain",)).get_content().strip() == "Hi"


def test_followup_headers_thread_the_message(pdf):
    raw = build_email(
        sender="a@gmail.com",
        to="jane@stripe.com",
        subject="Re: Hello",
        body="x",
        pdf=None,
        in_reply_to="<abc@mail.gmail.com>",
        references=["<abc@mail.gmail.com>"],
    )
    m = parse(raw)
    assert m["In-Reply-To"] == "<abc@mail.gmail.com>"
    assert m["References"] == "<abc@mail.gmail.com>"
    assert list(m.iter_attachments()) == []


@pytest.mark.parametrize("field", ["to", "subject", "sender"])
def test_header_injection_is_refused(field, pdf):
    args = {"sender": "a@gmail.com", "to": "j@x.com", "subject": "s", "body": "b", "pdf": None}
    args[field] = "evil\r\nBcc: spam@x.com"
    with pytest.raises(ValidationError, match="line break"):
        build_email(**args)


def test_missing_or_non_pdf_attachment(tmp_path):
    with pytest.raises(ValidationError, match="not found"):
        build_email(sender="a@x.com", to="j@x.com", subject="s", body="b", pdf=tmp_path / "no.pdf")
    txt = tmp_path / "r.txt"
    txt.write_text("x")
    with pytest.raises(ValidationError, match="PDF"):
        build_email(sender="a@x.com", to="j@x.com", subject="s", body="b", pdf=txt)


def test_oversized_attachment(tmp_path):
    big = tmp_path / "big.pdf"
    big.write_bytes(b"0" * (20 * 1024 * 1024 + 1))
    with pytest.raises(ValidationError, match="20 MB"):
        build_email(sender="a@x.com", to="j@x.com", subject="s", body="b", pdf=big)


# --- GmailClient over a mocked transport ---------------------------------------------------------


def make_client(tmp_path, handler):
    (tmp_path / "a.json").write_text(
        json.dumps({"client_id": "cid", "client_secret": "sec", "refresh_token": "rt"})
    )
    return GmailClient(tmp_path, http=httpx.Client(transport=httpx.MockTransport(handler)))


def test_send_refreshes_token_then_posts_raw_with_thread(tmp_path):
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req)
        if req.url.host == "oauth2.googleapis.com":
            assert b"refresh_token=rt" in req.content
            return httpx.Response(200, json={"access_token": "tok", "expires_in": 3600})
        assert req.headers["authorization"] == "Bearer tok"
        body = json.loads(req.content)
        assert body["threadId"] == "T1"
        assert base64.urlsafe_b64decode(body["raw"] + "==") == b"RAW"
        return httpx.Response(200, json={"id": "M1", "threadId": "T1"})

    client = make_client(tmp_path, handler)
    sent = client.send("a", b"RAW", thread_id="T1")
    assert (sent.message_id, sent.thread_id) == ("M1", "T1")
    client.send("a", b"RAW", thread_id="T1")
    assert sum(r.url.host == "oauth2.googleapis.com" for r in calls) == 1  # token is cached


def test_thread_messages_reads_headers(tmp_path):
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "t", "expires_in": 3600})
        assert req.url.path.endswith("/threads/T1")
        assert req.url.params["format"] == "metadata"
        hdr = lambda n, v: {"name": n, "value": v}  # noqa: E731
        return httpx.Response(
            200,
            json={
                "messages": [
                    {
                        "id": "M1",
                        "payload": {
                            "headers": [hdr("From", "Me <a@gmail.com>"), hdr("Message-ID", "<1@x>")]
                        },
                    },
                    {
                        "id": "M2",
                        "payload": {
                            "headers": [hdr("From", "jane@stripe.com"), hdr("Message-Id", "<2@x>")]
                        },
                    },
                ]
            },
        )

    msgs = make_client(tmp_path, handler).thread_messages("a", "T1")
    assert [(m.rfc_message_id, m.from_address) for m in msgs] == [
        ("<1@x>", "a@gmail.com"),
        ("<2@x>", "jane@stripe.com"),
    ]


def test_api_error_is_a_readable_exception(tmp_path):
    def handler(req):
        if req.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "t", "expires_in": 3600})
        return httpx.Response(403, json={"error": {"message": "Rate Limit Exceeded"}})

    with pytest.raises(RuntimeError, match="Rate Limit Exceeded"):
        make_client(tmp_path, handler).send("a", b"x", thread_id=None)


def test_missing_token_file_names_the_fix(tmp_path):
    client = GmailClient(tmp_path, http=httpx.Client(transport=httpx.MockTransport(lambda r: None)))
    with pytest.raises(RuntimeError, match="no Gmail token"):
        client.send("zzz", b"x", thread_id=None)


def test_fake_client_records_sends_and_threads():
    fake = FakeMailClient()
    first = fake.send("a", b"one", thread_id=None)
    second = fake.send("a", b"two", thread_id=first.thread_id)
    assert second.thread_id == first.thread_id
    assert len(fake.sent) == 2
    assert [m.rfc_message_id for m in fake.thread_messages("a", first.thread_id)] == [
        first.rfc_message_id,
        second.rfc_message_id,
    ]


def test_5xx_on_send_is_ambiguous_not_a_definite_refusal(tmp_path):
    from job_outreach.outbox.gmail import AmbiguousSend

    def handler(req):
        if req.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "t", "expires_in": 3600})
        return httpx.Response(503, json={"error": {"message": "backend error"}})

    with pytest.raises(AmbiguousSend) as exc:
        make_client(tmp_path, handler).send("a", b"x", thread_id=None)
    assert not isinstance(exc.value, RuntimeError)
