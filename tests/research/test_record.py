import pytest

from job_outreach.models import Company, Message, Person, Role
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


def test_duplicate_in_one_batch_takes_one_slot_and_merges(repo):
    base = [finding(i) for i in range(MAX_PEOPLE_PER_COMPANY - 2)]
    record_contacts(repo, {"domain": "e.com", "name": "E"}, base)
    out = record_contacts(
        repo,
        {"domain": "e.com", "name": "E"},
        [finding(70, degree="2nd"), finding(70, why="same team"), finding(71)],
    )
    assert [a["linkedin_id"] for a in out["accepted"]] == ["pat-70", "pat-71"]
    assert out["rejected"] == []
    p = repo.get(Person, "pat-70")
    assert p.degree == 2 and p.why == "same team"


def test_person_stored_at_other_company_is_not_moved(repo):
    record_contacts(repo, {"domain": "f.com", "name": "F"}, [finding(1)])
    out = record_contacts(repo, {"domain": "g.com", "name": "G"}, [finding(1)])
    assert out["accepted"] == [] and "already stored under f.com" in out["rejected"][0]["reason"]
    assert repo.get(Person, "pat-1").company_domain == "f.com"


def test_non_string_fields_reject_only_that_entry(repo):
    out = record_contacts(
        repo,
        {"domain": "h.com", "name": "H"},
        [{"name": 5, "title": ["x"], "url": "https://www.linkedin.com/in/z"}, finding(2)],
    )
    assert len(out["accepted"]) == 1 and len(out["rejected"]) == 1


ROLE = {
    "source": "jobright", "source_job_id": "1", "company": "Stripe", "company_domain": "stripe.com",
    "title": "Forward Deployed Engineer", "job_url": "https://jobright.ai/jobs/info/1",
    "score": 0.9, "details": '{"must_have": ["Python"]}',
}  # fmt: skip


def store(repo, *people, **company):
    return record_contacts(repo, {"domain": "stripe.com", "name": "Stripe", **company}, people)


def note_of(repo, i=1):
    return repo.get(Message, f"pat-{i}:linkedin_invite:0")


def test_rank_brief_role_and_note_are_stored(repo):
    repo.upsert(Role, ROLE)
    out = store(repo, finding(1, rank=1, role_key="jobright:1", note="Hi Pat, hello. Dharmil"),
                brief="Needs an FDE.")  # fmt: skip
    assert out["rejected"] == [] and out["accepted"][0]["rank"] == 1
    assert repo.get(Company, "stripe.com").brief == "Needs an FDE."
    assert note_of(repo).body == "Hi Pat, hello. Dharmil" and note_of(repo).status == "draft"


def test_a_second_research_run_never_replaces_a_note(repo):
    store(repo, finding(1, note="first"))
    store(repo, finding(1, note="second"))
    assert note_of(repo).body == "first"


def test_bad_notes_are_reported_but_the_person_is_kept(repo):
    out = store(repo, finding(1, note="x" * 301), finding(2, note="Hi [[EDIT ME]]"))
    assert len(out["accepted"]) == 2 and len(out["rejected"]) == 2
    assert note_of(repo, 1) is None and note_of(repo, 2) is None


def test_unknown_role_key_is_rejected(repo):
    out = store(repo, finding(1, role_key="jobright:404"))
    assert out["accepted"] == [] and "no such role" in out["rejected"][0]["reason"]


def test_context_has_open_roles_best_first_and_the_profile(repo):
    repo.upsert(Company, {"domain": "stripe.com", "name": "Stripe"})
    repo.upsert(Role, ROLE)
    repo.upsert(Role, {**ROLE, "source_job_id": "2", "score": 0.95, "title": "Best"})
    repo.upsert(Role, {**ROLE, "source_job_id": "3", "score": 1.0, "status": "skipped"})
    ctx = research_context(repo, "stripe.com", "facts")
    assert [r["title"] for r in ctx["open_roles"]] == ["Best", "Forward Deployed Engineer"]
    assert ctx["open_roles"][0]["details"] == {"must_have": ["Python"]}
    assert ctx["my_profile"] == "facts"
