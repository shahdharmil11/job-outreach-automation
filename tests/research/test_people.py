import pytest

from job_outreach.models import ContactType
from job_outreach.research.people import (
    classify_title,
    linkedin_id_from_url,
    normalize_finding,
    split_name,
)


@pytest.mark.parametrize(
    "url,expected",
    [
        ("https://www.linkedin.com/in/Jane-Doe-123/", "jane-doe-123"),
        ("https://linkedin.com/in/jane-doe?miniProfileUrn=x#top", "jane-doe"),
        ("http://www.linkedin.com/in/jane%C3%A9/details/", "janeé"),
    ],
)
def test_linkedin_id(url, expected):
    assert linkedin_id_from_url(url) == expected


@pytest.mark.parametrize(
    "url",
    ["https://example.com/in/x", "https://www.linkedin.com/company/stripe", "not a url", ""],
)
def test_linkedin_id_rejects_non_profiles(url):
    with pytest.raises(ValueError):
        linkedin_id_from_url(url)


@pytest.mark.parametrize(
    "name,expected",
    [
        ("Jane Doe", ("Jane", "Doe")),
        ("Jane Q. Doe, PhD", ("Jane", "Doe")),
        ("  Mary Ann  van der Berg ", ("Mary", "Ann van der Berg")),
        ("Jane Doe Jr.", ("Jane", "Doe")),
        ("Madonna", None),
    ],
)
def test_split_name(name, expected):
    if expected is None:
        with pytest.raises(ValueError):
            split_name(name)
    else:
        assert split_name(name) == expected


@pytest.mark.parametrize(
    "title,expected",
    [
        ("Engineering Manager, Payments", ContactType.HIRING_MANAGER),
        ("Director of Engineering", ContactType.HIRING_MANAGER),
        ("Head of Infrastructure", ContactType.HIRING_MANAGER),
        ("Technical Recruiter", ContactType.RECRUITER),
        ("Senior Talent Acquisition Partner", ContactType.RECRUITER),
        ("Software Engineer II", ContactType.TEAM_MEMBER),
        ("Staff Software Engineer", ContactType.TEAM_MEMBER),
        ("Product Manager", ContactType.TEAM_MEMBER),
        ("Account Executive", ContactType.TEAM_MEMBER),
    ],
)
def test_classify_title(title, expected):
    assert classify_title(title) is expected


def test_recruiter_beats_manager_words():
    assert classify_title("Recruiting Manager") is ContactType.RECRUITER


def test_normalize_finding_builds_person_dict():
    p = normalize_finding(
        {
            "name": "Jane Doe",
            "title": "Engineering Manager",
            "url": "https://www.linkedin.com/in/jane-doe/?x=1",
            "degree": "2nd",
            "why": "manages Payments infra",
        },
        "Stripe.com",
    )
    assert p == {
        "linkedin_id": "jane-doe",
        "full_name": "Jane Doe",
        "first": "Jane",
        "last": "Doe",
        "company_domain": "stripe.com",
        "title": "Engineering Manager",
        "contact_type": "hiring_manager",
        "linkedin_url": "https://www.linkedin.com/in/jane-doe",
        "degree": 2,
        "why": "manages Payments infra",
    }


def test_normalize_finding_degree_one_is_connection():
    p = normalize_finding(
        {"name": "Al Roe", "title": "Software Engineer", "url": "linkedin.com/in/al", "degree": 1},
        "x.com",
    )
    assert p["contact_type"] == "connection" and p["degree"] == 1


def test_normalize_finding_explicit_type_wins_and_unknown_degree_dropped():
    p = normalize_finding(
        {
            "name": "Al Roe",
            "title": "SWE",
            "url": "https://www.linkedin.com/in/al",
            "degree": "3rd+",
            "type": "alum",
        },
        "x.com",
    )
    assert p["contact_type"] == "alum" and p["degree"] == 3


def test_normalize_finding_missing_fields_raise():
    with pytest.raises(ValueError, match="title"):
        normalize_finding({"name": "A B", "url": "https://www.linkedin.com/in/ab"}, "x.com")


def test_linkedin_id_with_slash_is_rejected():
    with pytest.raises(ValueError):
        linkedin_id_from_url("https://www.linkedin.com/in/a%2Fb")
