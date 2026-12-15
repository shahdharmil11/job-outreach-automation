from daily_helpers import add_role

from job_outreach.daily.plan import plan_daily
from job_outreach.models import Company, Person


def add_company(repo, domain, **kw):
    repo.upsert(Company, {"domain": domain, "name": domain.split(".")[0].title(), **kw})


def add_person(repo, domain, pid="p1"):
    repo.upsert(
        Person,
        {
            "linkedin_id": pid, "full_name": "A B", "first": "A", "last": "B",
            "company_domain": domain, "title": "EM", "contact_type": "hiring_manager",
            "linkedin_url": f"https://www.linkedin.com/in/{pid}",
        },
    )  # fmt: skip


def test_best_scored_companies_first_and_limited(repo):
    add_role(repo, "1", "low.com", 0.2)
    add_role(repo, "2", "high.com", 0.9)
    add_role(repo, "3", "mid.com", 0.5)
    plan = plan_daily(repo, limit=2)
    assert [c.domain for c in plan.companies] == ["high.com", "mid.com"]


def test_skipped_applied_and_zero_score_roles_are_ignored(repo):
    add_role(repo, "1", "skip.com", 0.9, status="skipped")
    add_role(repo, "2", "done.com", 0.9, status="applied")
    add_role(repo, "3", "amazon.com", 0.0)
    add_role(repo, "4", "kept.com", 0.4, status="kept")
    assert [c.domain for c in plan_daily(repo).companies] == ["kept.com"]


def test_company_score_is_its_best_role_and_it_appears_once(repo):
    add_role(repo, "1", "a.com", 0.3)
    add_role(repo, "2", "a.com", 0.8)
    add_role(repo, "3", "b.com", 0.5)
    plan = plan_daily(repo)
    assert [c.domain for c in plan.companies] == ["a.com", "b.com"]


def test_research_only_when_no_people_and_pattern_only_when_unconfirmed(repo):
    add_role(repo, "1", "new.com", 0.9)
    add_role(repo, "2", "researched.com", 0.8)
    add_person(repo, "researched.com")
    add_role(repo, "3", "known.com", 0.7)
    add_company(
        repo,
        "known.com",
        status="confirmed",
        email_pattern="{first}.{last}",
        pattern_source="provider",
    )
    by = {c.domain: c for c in plan_daily(repo).companies}
    assert (by["new.com"].research, by["new.com"].pattern) == (True, True)
    assert (by["researched.com"].research, by["researched.com"].pattern) == (False, True)
    assert (by["known.com"].research, by["known.com"].pattern) == (True, False)


def test_companies_with_nothing_to_do_are_dropped_and_dont_use_the_limit(repo):
    add_role(repo, "1", "done.com", 0.9)
    add_person(repo, "done.com")
    add_company(
        repo,
        "done.com",
        status="confirmed",
        email_pattern="{first}.{last}",
        pattern_source="provider",
    )
    add_role(repo, "2", "todo.com", 0.1)
    assert [c.domain for c in plan_daily(repo, limit=1).companies] == ["todo.com"]


def test_steps_list_is_ordered_research_then_pattern(repo):
    add_role(repo, "1", "a.com", 0.9)
    plan = plan_daily(repo)
    assert plan.steps() == [("research", "a.com"), ("find-pattern", "a.com")]


def test_pattern_step_is_dropped_once_the_company_credits_are_spent(repo):
    add_role(repo, "1", "a.com", 0.9)
    repo.append_lookup({"provider": "rocketreach", "domain": "a.com", "query": "q", "credits": 2,
                        "result_summary": "x"})  # fmt: skip
    assert plan_daily(repo).steps() == [("research", "a.com")]
