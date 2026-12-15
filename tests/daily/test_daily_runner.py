import json
from dataclasses import dataclass, field

from daily_helpers import add_role

from job_outreach.daily.runner import DAILY_STEPS, DailyRunner
from job_outreach.runs.models import Run, RunStatus
from job_outreach.runs.runner import RunResult


def daily_run(id_=7):
    return Run(
        id=id_, command="daily", arg=None, model="sonnet", status=RunStatus.RUNNING,
        queued_at="2026-12-14T10:00:00+00:00",
    )  # fmt: skip


@dataclass
class Inner:
    cost: float = 0.5
    fail: set = field(default_factory=set)  # commands whose result is an error
    stop_on: str | None = None
    seen: list = field(default_factory=list)

    def run(self, run, emit, should_stop):
        self.seen.append((run.command, run.arg, run.id))
        if run.command == self.stop_on:
            return RunResult(exit_code=-15, stopped=True)
        emit(json.dumps({"type": "system", "subtype": "init", "session_id": "child"}))
        emit(json.dumps({"type": "assistant", "message": {"content": [
            {"type": "text", "text": f"working on {run.prompt}"}]}}))  # fmt: skip
        emit(json.dumps({
            "type": "result", "is_error": run.command in self.fail, "result": f"{run.command} out",
            "total_cost_usd": self.cost, "num_turns": 3,
        }))  # fmt: skip
        return RunResult(exit_code=0)


@dataclass
class Drafts:
    calls: int = 0

    def __call__(self):
        self.calls += 1
        return type("R", (), {"created": ["a:email:0", "a:linkedin_invite:0"], "skipped": []})()


def collect(lines):
    out = []

    def emit(line):
        out.append(json.loads(line))

    return out, emit


def results(events):
    return [e for e in events if e.get("type") == "result"]


def test_non_daily_runs_are_delegated_untouched(repo):
    inner = Inner()
    r = Run(id=1, command="research", arg="a.com", model="sonnet", status=RunStatus.RUNNING,
            queued_at="x")  # fmt: skip
    DailyRunner(inner, repo, Drafts()).run(r, lambda line: None, lambda: False)
    assert inner.seen == [("research", "a.com", 1)]


def test_runs_collect_then_research_then_pattern_then_drafts_and_never_sends(repo):
    add_role(repo, "1", "a.com", 0.9)
    add_role(repo, "2", "b.com", 0.5)
    inner, drafts = Inner(), Drafts()
    events, emit = collect([])
    res = DailyRunner(inner, repo, drafts).run(daily_run(), emit, lambda: False)
    assert res.exit_code == 0 and not res.stopped
    assert [(c, a) for c, a, _ in inner.seen] == [
        ("collect-roles", None),
        ("research", "a.com"), ("find-pattern", "a.com"),
        ("research", "b.com"), ("find-pattern", "b.com"),
    ]  # fmt: skip
    assert {c for c, _, _ in inner.seen} <= set(DAILY_STEPS) and "send" not in DAILY_STEPS
    assert drafts.calls == 1
    assert {i for _, _, i in inner.seen} == {7}  # children log under the daily run's id


def test_child_results_and_inits_are_folded_into_one_result_with_total_cost(repo):
    add_role(repo, "1", "a.com", 0.9)
    events, emit = collect([])
    DailyRunner(Inner(cost=0.5), repo, Drafts()).run(daily_run(), emit, lambda: False)
    (final,) = results(events)
    assert final["total_cost_usd"] == 1.5 and final["num_turns"] == 9 and not final["is_error"]
    assert "2 drafts" in final["result"]
    assert len([e for e in events if e.get("subtype") == "init"]) == 1
    texts = json.dumps(events)
    assert "Step 1/" in texts and "collect-roles" in texts


def test_one_failing_step_does_not_stop_the_rest(repo):
    add_role(repo, "1", "a.com", 0.9)
    inner, drafts = Inner(fail={"research"}), Drafts()
    events, emit = collect([])
    DailyRunner(inner, repo, drafts).run(daily_run(), emit, lambda: False)
    assert ("find-pattern", "a.com", 7) in inner.seen and drafts.calls == 1
    (final,) = results(events)
    assert not final["is_error"] and "research a.com failed" in final["result"]


def test_all_steps_failing_is_an_error(repo):
    add_role(repo, "1", "a.com", 0.9)
    events, emit = collect([])
    inner = Inner(fail={"collect-roles", "research", "find-pattern"})
    DailyRunner(inner, repo, Drafts()).run(daily_run(), emit, lambda: False)
    assert results(events)[0]["is_error"]


def test_stops_starting_steps_once_the_run_budget_is_spent(repo):
    for i, d in enumerate(["a.com", "b.com", "c.com"]):
        add_role(repo, str(i), d, 0.9 - i / 10)
    inner = Inner(cost=20.0)  # daily budget is 40
    events, emit = collect([])
    DailyRunner(inner, repo, Drafts()).run(daily_run(), emit, lambda: False)
    assert len(inner.seen) == 2
    assert "budget" in results(events)[0]["result"]


def test_stop_button_stops_the_whole_pipeline(repo):
    add_role(repo, "1", "a.com", 0.9)
    inner, drafts = Inner(stop_on="research"), Drafts()
    events, emit = collect([])
    res = DailyRunner(inner, repo, drafts).run(daily_run(), emit, lambda: False)
    assert res.stopped and drafts.calls == 0 and len(inner.seen) == 2
    assert results(events)[0]["total_cost_usd"] == 0.5  # money spent before Stop is recorded


def test_stop_requested_between_steps(repo):
    add_role(repo, "1", "a.com", 0.9)
    inner = Inner()
    flags = iter([False, True, True, True, True])
    res = DailyRunner(inner, repo, Drafts()).run(
        daily_run(), lambda line: None, lambda: next(flags, True)
    )
    assert res.stopped and len(inner.seen) == 1


def test_draft_step_crash_is_reported_not_raised(repo):
    def boom():
        raise RuntimeError("no settings")

    events, emit = collect([])
    DailyRunner(Inner(), repo, boom).run(daily_run(), emit, lambda: False)
    assert "drafts failed" in results(events)[0]["result"]


def test_make_drafts_merges_first_drafts_and_due_followups():
    from job_outreach.daily.runner import make_drafts

    class Box:
        def create_drafts(self):
            return type("R", (), {"created": ["a"], "skipped": [("x", "no email")]})()

        def create_followups(self):
            return type("R", (), {"created": ["b"], "skipped": []})()

    got = make_drafts(Box())
    assert got.created == ["a", "b"] and got.skipped == [("x", "no email")]


def test_a_step_that_could_overshoot_the_run_budget_is_not_started(repo):
    add_role(repo, "1", "a.com", 0.9)
    # after collect 20.5 of 40 is left: research (up to 5) starts; then 1 is left: pattern does not
    inner = Inner(cost=19.5)
    DailyRunner(inner, repo, Drafts()).run(daily_run(), lambda line: None, lambda: False)
    assert [c for c, _, _ in inner.seen] == ["collect-roles", "research"]
