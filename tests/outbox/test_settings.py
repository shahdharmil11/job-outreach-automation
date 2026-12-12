import json

import pytest

from job_outreach.models import ValidationError
from job_outreach.outbox.settings import Sender, Settings, load_settings, save_settings


def test_defaults_are_placeholders_and_valid(tmp_path):
    s = load_settings(tmp_path / "settings.json")
    assert s.senders == ()
    assert s.linkedin_daily_cap == 15
    assert s.linkedin_weekly_cap == 80
    assert "[[" in s.email_body  # sample template must be replaced before approval


def test_roundtrip(tmp_path):
    path = tmp_path / "settings.json"
    s = Settings(senders=(Sender(id="a", email="a@gmail.com", started_on="2026-12-01"),))
    save_settings(path, s)
    assert load_settings(path) == s


def test_unknown_key_is_rejected(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"nope": 1}))
    with pytest.raises(ValidationError, match="nope"):
        load_settings(path)


def test_invalid_json_is_a_validation_error(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("{")
    with pytest.raises(ValidationError, match="not valid JSON"):
        load_settings(path)


@pytest.mark.parametrize(
    "bad",
    [
        {"senders": [{"id": "a", "email": "not-an-email"}]},
        {"senders": [{"id": "a", "email": "a@x.com"}, {"id": "a", "email": "b@x.com"}]},
        {"senders": [{"id": "a", "email": "a@x.com", "daily_cap": 0}]},
        {"linkedin_daily_cap": -1},
        {"window_start_hour": 18, "window_end_hour": 9},
        {"timezone": "Mars/Base"},
        {"followup_days": [4]},
    ],
)
def test_validation(tmp_path, bad):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps(bad))
    with pytest.raises(ValidationError):
        load_settings(path)


def test_save_is_atomic_and_creates_parent(tmp_path):
    path = tmp_path / "deep" / "settings.json"
    save_settings(path, Settings())
    assert path.exists()
    assert not list(path.parent.glob("*.tmp"))
