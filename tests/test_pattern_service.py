from datetime import UTC, datetime

import pytest

from job_outreach.models import Company, CompanyStatus, ValidationError
from job_outreach.patterns import Sample
from job_outreach.patterns.service import (
    DAILY_CREDIT_CAP,
    PER_COMPANY_CREDIT_CAP,
    BudgetDecision,
    check_budget,
    guess_email,
    resolve_pattern,
)
from job_outreach.store import Repo

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)


@pytest.fixture
def repo():
    r = Repo.open(":memory:", now=lambda: NOW)
    yield r
    r.close()


def samples2():
    return [
        Sample("Jane", "Doe", "jane.doe@acme.com"),
        Sample("Bo", "Li", "bo.li@acme.com"),
    ]


def test_resolve_creates_company_confirmed_with_mx(repo):
    c = resolve_pattern(repo, "acme.com", "Acme", samples2(), mx_check=lambda d: True)
    assert c.status is CompanyStatus.CONFIRMED
    assert (c.email_pattern, c.pattern_evidence, c.mx_ok) == ("{first}.{last}", 2, True)
    assert c.pattern_source.value == "samples"
    assert c.pattern_checked_at is not None
    assert repo.get(Company, "acme.com") == c


def test_resolve_single_sample_is_guessed(repo):
    c = resolve_pattern(
        repo, "acme.com", "Acme", [Sample("Jane", "Doe", "jdoe@acme.com")], mx_check=lambda d: True
    )
    assert c.status is CompanyStatus.GUESSED
    assert c.email_pattern == "{f}{last}"


def test_resolve_no_match_leaves_unknown_and_never_overwrites(repo):
    resolve_pattern(repo, "acme.com", "Acme", samples2(), mx_check=lambda d: True)
    c = resolve_pattern(
        repo, "acme.com", "Acme", [Sample("A", "B", "zzz@acme.com")], mx_check=lambda d: True
    )
    assert c.status is CompanyStatus.CONFIRMED
    assert c.email_pattern == "{first}.{last}"


def test_resolve_does_not_downgrade_provider_confirmation(repo):
    repo.upsert(
        Company,
        {
            "domain": "acme.com",
            "name": "Acme",
            "email_pattern": "{f}{last}",
            "pattern_source": "provider",
            "status": "confirmed",
        },
    )
    c = resolve_pattern(
        repo, "acme.com", "Acme", [Sample("Jane", "Doe", "jane.doe@acme.com")], lambda d: True
    )
    assert c.email_pattern == "{f}{last}"
    assert c.status is CompanyStatus.CONFIRMED


def test_resolve_mx_false_is_recorded(repo):
    c = resolve_pattern(repo, "acme.com", "Acme", samples2(), mx_check=lambda d: False)
    assert c.mx_ok is False


def test_resolve_mx_unknown_does_not_set_mx(repo):
    c = resolve_pattern(repo, "acme.com", "Acme", samples2(), mx_check=lambda d: None)
    assert c.mx_ok is None


def test_guess_email_needs_pattern(repo):
    with pytest.raises(ValidationError, match="no email pattern"):
        guess_email(repo, "acme.com", "Jane", "Doe")
    resolve_pattern(repo, "acme.com", "Acme", samples2(), mx_check=lambda d: True)
    assert guess_email(repo, "acme.com", "Jane", "Doe") == "jane.doe@acme.com"


def test_budget_allows_then_caps_per_company(repo):
    assert check_budget(repo, "acme.com", 1) == BudgetDecision(True, "ok")
    repo.append_lookup({"provider": "hunter", "domain": "acme.com", "query": "q", "credits": 1})
    repo.append_lookup({"provider": "apollo", "domain": "acme.com", "query": "q", "credits": 1})
    d = check_budget(repo, "acme.com", 1)
    assert not d.allowed and "acme.com" in d.reason
    assert PER_COMPANY_CREDIT_CAP == 2
    assert check_budget(repo, "other.com", 1).allowed


def test_budget_daily_cap_uses_utc_day(repo):
    for i in range(DAILY_CREDIT_CAP):
        repo.append_lookup(
            {"provider": "hunter", "domain": f"c{i}.com", "query": "q", "credits": 1}
        )
    d = check_budget(repo, "new.com", 1)
    assert not d.allowed and "daily" in d.reason
    # domain unknown: only the daily cap applies
    assert not check_budget(repo, None, 1).allowed


def test_budget_cached_confirmed_company_needs_no_lookup(repo):
    resolve_pattern(repo, "acme.com", "Acme", samples2(), mx_check=lambda d: True)
    d = check_budget(repo, "acme.com", 1)
    assert not d.allowed and "cached" in d.reason


def test_weaker_batch_cannot_downgrade_samples_confirmed(repo):
    resolve_pattern(repo, "acme.com", "Acme", samples2(), mx_check=lambda d: True)
    mixed = [
        Sample("Al", "Wu", "awu@acme.com"),
        Sample("Cy", "Ng", "cng@acme.com"),
        Sample("Ed", "Fox", "ed.fox@acme.com"),
        Sample("Gus", "Hall", "gus@acme.com"),
    ]
    c = resolve_pattern(repo, "acme.com", "Acme", mixed, mx_check=lambda d: True)
    assert c.status is CompanyStatus.CONFIRMED
    assert c.email_pattern == "{first}.{last}"


def test_budget_normalizes_domain_and_rejects_nonpositive(repo):
    repo.append_lookup({"provider": "hunter", "domain": "acme.com", "query": "q", "credits": 2})
    assert not check_budget(repo, " Acme.COM ", 1).allowed
    assert not check_budget(repo, "x.com", 0).allowed
