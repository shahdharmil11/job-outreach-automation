from datetime import UTC, datetime

import pytest

from job_outreach.models import ValidationError
from job_outreach.roles.normalize import normalize_raw

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)


def raw(**kw):
    base = {
        "job_url": "https://jobright.ai/jobs/info/65f0a1b2c3d4e5f6a7b8c9d0",
        "title": "Software Engineer, Infrastructure",
        "company": "Stripe",
        "company_url": "https://www.stripe.com/jobs",
        "location": "San Francisco, CA",
        "posted": "3 hours ago",
    }
    base.update(kw)
    return base


def test_basic_fields():
    d = normalize_raw(raw(), NOW)
    assert d["source"] == "jobright"
    assert d["source_job_id"] == "65f0a1b2c3d4e5f6a7b8c9d0"
    assert d["company_domain"] == "stripe.com"
    assert d["posted_at"] == "2026-12-12T09:00:00+00:00"
    assert d["job_url"].startswith("https://jobright.ai/")


def test_explicit_job_id_and_domain_win():
    d = normalize_raw(raw(job_id="abc", company_domain="Stripe.COM", company_url=None), NOW)
    assert d["source_job_id"] == "abc"
    assert d["company_domain"] == "stripe.com"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("just now", "2026-12-12T12:00:00+00:00"),
        ("12 minutes ago", "2026-12-12T11:48:00+00:00"),
        ("1 hour ago", "2026-12-12T11:00:00+00:00"),
        ("2 days ago", "2026-12-10T12:00:00+00:00"),
        ("yesterday", "2026-12-11T12:00:00+00:00"),
        ("2026-12-12T08:30:00+00:00", "2026-12-12T08:30:00+00:00"),
        ("Posted on a whim", None),
        (None, None),
    ],
)
def test_posted_parsing(text, expected):
    assert normalize_raw(raw(posted=text), NOW).get("posted_at") == expected


@pytest.mark.parametrize(
    ("title", "level"),
    [
        ("Senior Software Engineer", "senior"),
        ("Staff Machine Learning Engineer", "staff"),
        ("Software Engineer Intern", "intern"),
        ("New Grad Software Engineer", "entry"),
        ("Junior Backend Developer", "entry"),
        ("Software Engineer II", "mid"),
        ("Software Engineer", None),
    ],
)
def test_level_inference(title, level):
    assert normalize_raw(raw(title=title), NOW).get("level") == level


def test_explicit_level_kept():
    assert normalize_raw(raw(title="Software Engineer", level="mid"), NOW)["level"] == "mid"


def test_remote_and_ats():
    d = normalize_raw(
        raw(location="Remote, US", apply_url="https://boards.greenhouse.io/stripe/jobs/1"), NOW
    )
    assert d["remote"] is True
    assert d["ats"] == "greenhouse"
    assert "remote" not in normalize_raw(raw(location="Austin, TX"), NOW)


def test_liked_only_when_true():
    assert normalize_raw(raw(liked=True), NOW)["liked"] is True
    assert "liked" not in normalize_raw(raw(liked=False), NOW)


def test_no_id_no_domain_rejected():
    with pytest.raises(ValidationError, match="job id"):
        normalize_raw(raw(job_url="https://jobright.ai/jobs"), NOW)
    with pytest.raises(ValidationError, match="company domain"):
        normalize_raw(raw(company_url=None), NOW)


def test_aggregator_domain_rejected():
    with pytest.raises(ValidationError, match="company domain"):
        normalize_raw(raw(company_url="https://www.linkedin.com/company/stripe"), NOW)


def test_missing_required_text():
    with pytest.raises(ValidationError, match="title"):
        normalize_raw(raw(title="  "), NOW)


def test_naive_and_date_only_posted_become_utc_aware():
    assert normalize_raw(raw(posted="2026-12-12"), NOW)["posted_at"] == "2026-12-12T00:00:00+00:00"
    d = normalize_raw(raw(posted="2026-12-12T08:30:00"), NOW)
    assert d["posted_at"] == "2026-12-12T08:30:00+00:00"
