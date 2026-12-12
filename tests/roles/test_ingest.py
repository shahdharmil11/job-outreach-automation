from datetime import UTC, datetime

from job_outreach.models import Role, RoleStatus
from job_outreach.roles.ingest import ingest_roles
from job_outreach.store import Repo

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)


def item(n=1, **kw):
    base = {
        "job_id": f"job{n:04d}abcd",
        "job_url": f"https://jobright.ai/jobs/info/job{n:04d}abcd",
        "title": "Software Engineer, Infrastructure",
        "company": f"Co{n}",
        "company_url": f"https://co{n}.com",
        "location": "New York, NY",
        "posted": "2 hours ago",
    }
    base.update(kw)
    return base


def test_new_roles_saved_with_score():
    repo = Repo.open()
    report = ingest_roles(repo, [item(1), item(2)], NOW)
    assert (report.created, report.updated, report.skipped, report.errors) == (2, 0, 0, [])
    roles = repo.list(Role)
    assert len(roles) == 2
    assert all(r.score is not None and r.score_reason for r in roles)
    assert all(r.status is RoleStatus.NEW for r in roles)


def test_rerun_does_not_duplicate_or_reset_status():
    repo = Repo.open()
    ingest_roles(repo, [item(1)], NOW)
    repo.upsert(Role, {"source": "jobright", "source_job_id": "job0001abcd", "status": "kept"})
    report = ingest_roles(repo, [item(1)], NOW)
    assert (report.created, report.updated, report.unchanged) == (0, 0, 1)
    [r] = repo.list(Role)
    assert r.status is RoleStatus.KEPT


def test_liked_pass_marks_existing_and_later_unliked_pass_keeps_it():
    repo = Repo.open()
    ingest_roles(repo, [item(1)], NOW)
    ingest_roles(repo, [item(1, liked=True)], NOW)
    ingest_roles(repo, [item(1, liked=False)], NOW)
    [r] = repo.list(Role)
    assert r.liked is True
    assert r.score is not None and "liked" in r.score_reason


def test_stale_dropped_unless_liked():
    repo = Repo.open()
    report = ingest_roles(
        repo, [item(1, posted="3 days ago"), item(2, posted="3 days ago", liked=True)], NOW
    )
    assert report.skipped == 1
    assert report.skipped_reasons[0].startswith("job0001abcd")
    assert [r.source_job_id for r in repo.list(Role)] == ["job0002abcd"]


def test_unknown_posted_time_is_kept():
    repo = Repo.open()
    assert ingest_roles(repo, [item(1, posted=None)], NOW).created == 1


def test_bad_items_reported_not_fatal():
    repo = Repo.open()
    report = ingest_roles(repo, [item(1, company_url=None), item(2), "oops"], NOW)  # type: ignore[list-item]
    assert report.created == 1
    assert len(report.errors) == 2
    assert "company domain" in report.errors[0]
    assert report.errors[0].startswith("item 0")


def test_duplicate_within_batch_collapsed():
    repo = Repo.open()
    report = ingest_roles(repo, [item(1), item(1, liked=True)], NOW)
    assert report.created == 1
    assert repo.list(Role)[0].liked is True


def test_to_dict_shape():
    d = ingest_roles(Repo.open(), [item(1)], NOW).to_dict()
    assert d["created"] == 1
    assert set(d) >= {"created", "updated", "unchanged", "skipped", "errors", "skipped_reasons"}


def test_absolute_naive_date_does_not_abort_batch():
    repo = Repo.open()
    report = ingest_roles(repo, [item(1, posted="2026-12-10"), item(2)], NOW)
    assert report.skipped == 1 and report.created == 1 and report.errors == []
