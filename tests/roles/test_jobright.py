import json

import pytest

from job_outreach.models import Role
from job_outreach.roles.jobright import JobrightSignedOut, collect, jobs_in, to_raw
from job_outreach.roles.runner import CollectRunner
from job_outreach.runs.models import Run, RunStatus
from job_outreach.runs.runner import RunResult
from job_outreach.store import Repo


def item(i="1", **job):
    return {
        "displayScore": 83.4,
        "jobResult": {
            "jobId": i,
            "jobTitle": "Forward Deployed Engineer",
            "jobLocation": "United States",
            "publishTimeDesc": "2 hours ago",
            "isH1bSponsor": True,
            "salaryDesc": "$150K/yr - $190K/yr",
            "jobSummary": "Builds with customers.",
            "applyLink": "https://acme.com/apply",
            "qualifications": {"mustHave": ["Python"]},
            "jdCoreSkills": [{"skill": "React"}, {}],
            "personalSocialConnections": {
                "school": [
                    {"fullName": "Ana Alum", "linkedinUrl": "https://www.linkedin.com/in/ana",
                     "matchSchoolName": "Example University"},
                    {"fullName": "No Url"},
                ]
            },
            **job,
        },
        "companyResult": {"companyName": "Acme", "companyURL": "https://www.acme.com"},
    }  # fmt: skip


def body(*items):
    return json.dumps({"result": {"jobList": list(items)}})


class Page:
    def __init__(self, lists, signed_in=True):
        self.lists, self.signed_in, self.opened = lists, signed_in, []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def capture(self, url, **_):
        self.opened.append(url)
        return self.lists.get(url.rsplit("/", 1)[-1], [])

    def eval(self, _):
        return self.signed_in


@pytest.fixture(autouse=True)
def no_wait(monkeypatch):
    monkeypatch.setattr("job_outreach.roles.jobright.time.sleep", lambda _s: None)


def test_to_raw_keeps_what_research_needs():
    raw = to_raw(item())
    assert raw["job_url"] == "https://jobright.ai/jobs/info/1"
    assert (raw["match"], raw["h1b"], raw["company"]) == (83.4, True, "Acme")
    details = json.loads(raw["details"])
    assert details["must_have"] == ["Python"] and details["skills"] == ["React"]
    (person,) = details["people"]
    assert person["name"] == "Ana Alum" and person["relation"] == "alum (Example University)"


def test_to_raw_survives_missing_sections():
    raw = to_raw({"jobResult": {"jobId": "9"}, "companyResult": None})
    assert raw["job_id"] == "9" and raw["match"] is None and "liked" not in raw


@pytest.mark.parametrize("text", ["", "<html>", "[]", "{}", '{"result": null}', '{"result": {}}'])
def test_other_responses_are_ignored(text):
    assert jobs_in(text) == []


def test_collect_merges_lists_and_marks_liked():
    page = Page({"recommend": [body(item("1"), item("2")), body(item("2"))],
                 "liked": [body(item("2"))]})  # fmt: skip
    raws = {r["job_id"]: r for r in collect(open_tab=lambda: page)}
    assert set(raws) == {"1", "2"} and raws["2"]["liked"] and "liked" not in raws["1"]
    assert all("linkedin" not in u for u in page.opened)


def test_collect_signed_out():
    with pytest.raises(JobrightSignedOut):
        collect(open_tab=lambda: Page({}, signed_in=False))


def run_of(command):
    return Run(id=3, command=command, arg=None, model="sonnet", status=RunStatus.RUNNING,
               queued_at="t")  # fmt: skip


class Inner:
    seen = None

    def run(self, run, emit, should_stop):
        self.seen = run.command
        return RunResult(exit_code=0)


def run_collect(read, command="collect-roles"):
    repo, inner, lines = Repo.open(":memory:"), Inner(), []
    runner = CollectRunner(inner, repo, lambda: True, read)
    res = runner.run(run_of(command), lambda line: lines.append(json.loads(line)), lambda: False)
    assert res.exit_code == 0
    return repo, inner, lines


def test_collect_run_saves_roles_at_no_cost():
    repo, inner, lines = run_collect(lambda say: [to_raw(item())])
    (role,) = repo.list(Role)
    assert role.company_domain == "acme.com" and role.match == 83.4 and role.h1b
    assert inner.seen is None
    assert lines[-1]["total_cost_usd"] == 0.0 and not lines[-1]["is_error"]
    assert "1 new" in lines[-1]["result"]


def test_collect_run_reports_signed_out_and_empty():
    def signed_out(_say):
        raise JobrightSignedOut("Jobright is signed out")

    assert run_collect(signed_out)[2][-1]["is_error"]
    assert "no roles" in run_collect(lambda say: [])[2][-1]["result"]


def test_other_commands_are_passed_on():
    assert run_collect(lambda say: [], "daily")[1].seen == "daily"
