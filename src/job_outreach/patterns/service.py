"""Use cases around email patterns: resolve a company's pattern, guess addresses, lookup budget.

I/O stays at the edges: the store comes in as a `Repo`, DNS as an injected `mx_check`.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass

from job_outreach.models import Company, CompanyStatus, ValidationError
from job_outreach.patterns.core import Sample, candidate_address, infer_pattern
from job_outreach.store import Repo

PER_COMPANY_CREDIT_CAP = 2
DAILY_CREDIT_CAP = 10

MxCheck = Callable[[str], bool | None]  # True/False, or None when DNS could not be asked


def resolve_pattern(
    repo: Repo, domain: str, name: str, samples: Iterable[Sample], mx_check: MxCheck
) -> Company:
    """Infer the pattern from known addresses, then save it (and MX) on the company.

    Never downgrades a company already confirmed by a provider, and never writes empties.
    """
    result = infer_pattern(domain, samples)
    existing = repo.get(Company, domain.strip().lower())
    data: dict = {"domain": domain, "name": name, "mx_ok": mx_check(domain.strip().lower())}
    provider_confirmed = (
        existing is not None
        and existing.status is CompanyStatus.CONFIRMED
        and existing.pattern_source is not None
        and existing.pattern_source.value == "provider"
    )
    if existing is not None and existing.status is CompanyStatus.CONFIRMED:
        # only a stronger confirmed result may replace a confirmed pattern
        allow = result.status == "confirmed" and existing.pattern_evidence < result.evidence
    elif existing is not None and existing.status is CompanyStatus.CATCH_ALL:
        allow = False
    else:
        allow = True
    if result.pattern and not provider_confirmed and allow:
        data.update(
            email_pattern=result.pattern,
            pattern_confidence=result.confidence,
            pattern_evidence=result.evidence,
            pattern_source="samples",
            pattern_checked_at=repo._ts(),
            status=result.status,
        )
    return repo.upsert(Company, data)


def guess_email(repo: Repo, domain: str, first: str, last: str) -> str:
    company = repo.get(Company, domain.strip().lower())
    if company is None or not company.email_pattern:
        raise ValidationError(f"{domain}: no email pattern yet; run /find-pattern {domain}")
    return candidate_address(company.email_pattern, first, last, company.domain)


@dataclass(frozen=True)
class BudgetDecision:
    allowed: bool
    reason: str


def check_budget(repo: Repo, domain: str | None, credits: int = 1) -> BudgetDecision:
    """Gate for a paid lookup: cached confirmed pattern, 2 credits/company, 10 credits/day."""
    domain = domain.strip().lower() if domain else None
    if credits < 1:
        return BudgetDecision(False, "credits must be >= 1")
    day_start = repo._ts()[:10] + "T00:00:00+00:00"
    if repo.credits_spent(since=day_start) + credits > DAILY_CREDIT_CAP:
        return BudgetDecision(False, f"daily cap of {DAILY_CREDIT_CAP} credits reached")
    if domain:
        company = repo.get(Company, domain)
        if company and company.status is CompanyStatus.CONFIRMED:
            return BudgetDecision(False, f"{domain}: confirmed pattern is cached, no lookup needed")
        if repo.credits_spent(domain=domain) + credits > PER_COMPANY_CREDIT_CAP:
            return BudgetDecision(
                False, f"{domain}: per-company cap of {PER_COMPANY_CREDIT_CAP} credits reached"
            )
    return BudgetDecision(True, "ok")
