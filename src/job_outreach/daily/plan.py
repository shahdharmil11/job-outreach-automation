"""Which companies the daily run works on, and which steps each still needs. Pure and cheap."""

from __future__ import annotations

from dataclasses import dataclass

from job_outreach.models import Company, CompanyStatus, Person, Role, RoleStatus
from job_outreach.patterns.service import PER_COMPANY_CREDIT_CAP
from job_outreach.store import Repo

DEFAULT_LIMIT = 3  # companies per daily run: 2 people searches each, and the plan has 50 a month
_OPEN = (RoleStatus.NEW, RoleStatus.KEPT)


@dataclass(frozen=True)
class CompanyPlan:
    domain: str
    name: str
    score: float
    research: bool  # no contacts stored yet
    pattern: bool  # email pattern not confirmed yet


@dataclass(frozen=True)
class DailyPlan:
    companies: tuple[CompanyPlan, ...]

    def steps(self) -> list[tuple[str, str]]:
        """(command, domain) pairs: research first, then the pattern, company by company."""
        out: list[tuple[str, str]] = []
        for c in self.companies:
            if c.research:
                out.append(("research", c.domain))
            if c.pattern:
                out.append(("find-pattern", c.domain))
        return out


def plan_daily(repo: Repo, limit: int = DEFAULT_LIMIT) -> DailyPlan:
    best: dict[str, tuple[float, str]] = {}
    for role in repo.list(Role):
        if role.status not in _OPEN or not role.score or role.score <= 0:
            continue
        if role.company_domain not in best or role.score > best[role.company_domain][0]:
            best[role.company_domain] = (role.score, role.company)
    with_people = {p.company_domain for p in repo.list(Person)}
    picked: list[CompanyPlan] = []
    for domain, (score, name) in sorted(best.items(), key=lambda kv: (-kv[1][0], kv[0])):
        company = repo.get(Company, domain)
        research = domain not in with_people
        pattern = not (
            company is not None
            and company.status in (CompanyStatus.CONFIRMED, CompanyStatus.CATCH_ALL)
            and company.email_pattern
        ) and (repo.credits_spent(domain=domain) < PER_COMPANY_CREDIT_CAP)  # else nothing to try
        if research or pattern:
            picked.append(CompanyPlan(domain, name, score, research, pattern))
        if len(picked) >= limit:
            break
    return DailyPlan(tuple(picked))
