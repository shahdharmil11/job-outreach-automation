import pytest

from job_outreach.models import ValidationError
from job_outreach.outbox.compose import (
    LINKEDIN_INVITE_MAX,
    find_placeholders,
    render,
    validate_linkedin_invite,
)


def test_render_fills_known_fields():
    assert render("Hi {first} at {company}", {"first": "Jane", "company": "Stripe"}) == (
        "Hi Jane at Stripe"
    )


def test_render_unknown_field_is_a_clear_error():
    with pytest.raises(ValidationError, match="nickname"):
        render("Hi {nickname}", {"first": "Jane"})


def test_render_does_not_execute_attribute_access():
    with pytest.raises(ValidationError):
        render("{first.__class__}", {"first": "Jane"})


def test_render_keeps_literal_braces_escaped():
    assert render("{{x}} {first}", {"first": "J"}) == "{x} J"


def test_find_placeholders():
    assert find_placeholders("a [[EDIT ME: x]] b [[y]]") == ["[[EDIT ME: x]]", "[[y]]"]
    assert find_placeholders("clean") == []


def test_linkedin_invite_limit():
    validate_linkedin_invite("x" * LINKEDIN_INVITE_MAX)
    with pytest.raises(ValidationError, match="300"):
        validate_linkedin_invite("x" * (LINKEDIN_INVITE_MAX + 1))
