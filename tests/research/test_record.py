import pytest

from job_outreach.models import Company, Person
from job_outreach.research.record import MAX_PEOPLE_PER_COMPANY, record_contacts, research_context
from job_outreach.store import Repo


@pytest.fixture
def repo():
    return Repo.open(":memory:")


def finding(i, title="Software Engineer", **kw):
    return {
        "name": f"Pat Person{chr(97 + i)}",
        "title": title,
        "url": f"https://www.linkedin.com/in/pat-{i}",
        **kw,
    }


def test_creates_company_and_people(repo):
    out = record_contacts(
        repo,
        {"domain": "Stripe.com", "name": "Stripe"},
        [finding(1, "Engineering Manager"), finding(2)],
    )
    assert [a["linkedin_id"] for a in out["accepted"]] == ["pat-1", "pat-2"]
    assert out["rejected"] == []
    assert repo.get(Company, "stripe.com").name == "Stripe"
    assert len(repo.list(Person, company_domain="stripe.com")) == 2


def test_bad_finding_is_rejected_with_reason_others_kept(repo):
    out = record_contacts(
        repo,
        {"domain": "stripe.com", "name": "Stripe"},
        [finding(1), {"name": "No Url", "title": "x"}],
    )
    assert len(out["accepted"]) == 1
    assert out["rejected"][0]["reason"].startswith("url")


def test_requires_company_name_when_company_missing(repo):
    with pytest.raises(ValueError, match="name"):
        record_contacts(repo, {"domain": "new.com"}, [finding(1)])


def test_cap_per_company_keeps_highest_priority(repo):
    people = [finding(i) for i in range(MAX_PEOPLE_PER_COMPANY)]
    record_contacts(repo, {"domain": "a.com", "name": "A"}, people)
    out = record_contacts(
        repo,
        {"domain": "a.com", "name": "A"},
        [finding(50), finding(51, "Engineering Manager")],
    )
    # full already: nothing new fits, but existing ones can still be updated
    assert [r["linkedin_id"] for r in out["rejected"]] == ["pat-50", "pat-51"]
    assert all("cap" in r["reason"] for r in out["rejected"])
    again = record_contacts(repo, {"domain": "a.com", "name": "A"}, [finding(0, why="same team")])
    assert len(again["accepted"]) == 1


def test_within_one_call_priority_orders_who_fits(repo):
    batch = [finding(i) for i in range(MAX_PEOPLE_PER_COMPANY)] + [
        finding(90, "Director of Engineering")
    ]
    out = record_contacts(repo, {"domain": "b.com", "name": "B"}, batch)
    ids = {a["linkedin_id"] for a in out["accepted"]}
    assert "pat-90" in ids and len(ids) == MAX_PEOPLE_PER_COMPANY
    assert len(out["rejected"]) == 1


def test_rerun_does_not_downgrade_triaged_person(repo):
    record_contacts(repo, {"domain": "c.com", "name": "C"}, [finding(1)])
    repo.upsert(Person, {"linkedin_id": "pat-1", "status": "approved"})
    record_contacts(repo, {"domain": "c.com", "name": "C"}, [finding(1, why="new why")])
    p = repo.get(Person, "pat-1")
    assert p.status.value == "approved" and p.why == "new why"


def test_research_context(repo):
    record_contacts(repo, {"domain": "d.com", "name": "D"}, [finding(1)])
    ctx = research_context(repo, "D.com")
    assert ctx["domain"] == "d.com" and ctx["company"]["name"] == "D"
    assert ctx["people_found"] == 1 and ctx["slots_left"] == MAX_PEOPLE_PER_COMPANY - 1
    assert research_context(repo, "zzz.com")["company"] is None
