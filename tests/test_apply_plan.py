from job_outreach.apply.plan import Role, plan_roles


def role(company, url, title="Software Engineer"):
    return Role(company=company, title=title, url=url, location="NY")


def test_plan_marks_apply_and_skips():
    roles = [
        role("Commure", "https://jobs.ashbyhq.com/commure/1/application"),
        role("Amazon Web Services (AWS)", "https://www.amazon.jobs/en/jobs/1"),
        role("Twitch", "https://job-boards.greenhouse.io/twitch/jobs/2"),
        role("Acme", "https://acme.wd5.myworkdayjobs.com/x/job/y"),
        role("Truveta", "https://job-boards.greenhouse.io/truveta/jobs/6224827004"),
        role("NoUrl", ""),
    ]
    done = {"https://job-boards.greenhouse.io/truveta/jobs/6224827004"}
    out = {p.role.company: p for p in plan_roles(roles, already=done)}
    assert out["Commure"].action == "apply" and out["Commure"].ats == "ashby"
    assert out["Amazon Web Services (AWS)"].action == "skip"
    assert "Amazon" in out["Amazon Web Services (AWS)"].reason
    assert out["Twitch"].action == "skip"
    assert out["Acme"].action == "needs_login"
    assert out["Truveta"].action == "skip" and "already" in out["Truveta"].reason
    assert out["NoUrl"].action == "needs_you"


def test_dedupes_same_url_and_strips_tracking():
    roles = [
        role("A", "https://jobs.lever.co/a/1/apply?utm_source=jobright"),
        role("A", "https://jobs.lever.co/a/1/apply?jr_id=9"),
    ]
    plans = plan_roles(roles, already=set())
    assert [p.action for p in plans] == ["apply", "skip"]
    assert plans[0].role.url == "https://jobs.lever.co/a/1/apply"


def test_company_site_greenhouse_link_becomes_embed_form():
    roles = [role("Databricks", "https://databricks.com/company/careers/x/job?gh_jid=8910846002")]
    (p,) = plan_roles(roles, already=set())
    assert p.action == "apply" and p.ats == "greenhouse"
    assert p.role.url == "https://boards.greenhouse.io/embed/job_app?token=8910846002"
