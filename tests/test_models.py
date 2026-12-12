import pytest

from job_outreach.models import (
    Company,
    CompanyStatus,
    Message,
    MessageStatus,
    Person,
    Role,
    ValidationError,
    from_dict,
)


def role_data(**kw):
    base = {
        "source": "jobright",
        "source_job_id": "123",
        "company": "Stripe",
        "company_domain": "stripe.com",
        "title": "Software Engineer",
        "job_url": "https://jobright.ai/jobs/123",
    }
    return base | kw


def test_role_key_is_source_and_job_id():
    assert from_dict(Role, role_data()).key == "jobright:123"


def test_unknown_field_rejected():
    with pytest.raises(ValidationError, match="unknown field.*bogus"):
        from_dict(Role, role_data(bogus=1))


def test_missing_required_field_rejected():
    data = role_data()
    del data["title"]
    with pytest.raises(ValidationError, match="missing required.*title"):
        from_dict(Role, data)


def test_bad_enum_lists_allowed_values():
    with pytest.raises(ValidationError, match="status.*new, kept, skipped, applied"):
        from_dict(Role, role_data(status="maybe"))


def test_bool_is_strict():
    with pytest.raises(ValidationError, match="liked"):
        from_dict(Role, role_data(liked="yes"))


def test_domain_is_normalised_and_validated():
    assert from_dict(Role, role_data(company_domain="Stripe.COM")).company_domain == "stripe.com"
    with pytest.raises(ValidationError, match="company_domain"):
        from_dict(Role, role_data(company_domain="not a domain"))


def test_url_must_be_http():
    with pytest.raises(ValidationError, match="job_url"):
        from_dict(Role, role_data(job_url="javascript:alert(1)"))


def test_score_range():
    with pytest.raises(ValidationError, match="score"):
        from_dict(Role, role_data(score=1.5))


def test_timestamp_must_be_iso():
    with pytest.raises(ValidationError, match="posted_at"):
        from_dict(Role, role_data(posted_at="yesterday"))


def test_confirmed_company_needs_pattern_and_evidence():
    with pytest.raises(ValidationError, match="confirmed"):
        from_dict(Company, {"domain": "a.com", "name": "A", "status": "confirmed"})
    with pytest.raises(ValidationError, match="confirmed"):
        from_dict(
            Company,
            {
                "domain": "a.com",
                "name": "A",
                "status": "confirmed",
                "email_pattern": "{first}.{last}",
                "pattern_source": "samples",
                "pattern_evidence": 1,
            },
        )


def test_confirmed_company_accepts_two_samples_or_provider():
    for extra in (
        {"pattern_source": "samples", "pattern_evidence": 2},
        {"pattern_source": "provider"},
    ):
        c = from_dict(
            Company,
            {"domain": "a.com", "name": "A", "status": "confirmed", "email_pattern": "{f}{last}"}
            | extra,
        )
        assert c.status is CompanyStatus.CONFIRMED


def test_email_pattern_only_known_placeholders():
    with pytest.raises(ValidationError, match="email_pattern"):
        from_dict(Company, {"domain": "a.com", "name": "A", "email_pattern": "{nope}"})


def test_person_key_is_linkedin_id():
    p = from_dict(
        Person,
        {
            "linkedin_id": "jane-doe",
            "full_name": "Jane Doe",
            "first": "Jane",
            "last": "Doe",
            "company_domain": "a.com",
            "title": "EM",
            "contact_type": "hiring_manager",
            "linkedin_url": "https://www.linkedin.com/in/jane-doe",
        },
    )
    assert p.key == "jane-doe"


def test_message_key_and_defaults():
    m = from_dict(
        Message,
        {"person_id": "jane-doe", "channel": "email", "step": 0, "subject": "Hi", "body": "Yo"},
    )
    assert m.key == "jane-doe:email:0"
    assert m.status is MessageStatus.DRAFT


def test_message_step_range():
    with pytest.raises(ValidationError, match="step"):
        from_dict(Message, {"person_id": "j", "channel": "email", "step": 3, "body": "x"})
