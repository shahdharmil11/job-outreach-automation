from job_outreach.apply.ats import detect_ats, needs_account


def test_detects_common_boards():
    assert detect_ats("https://job-boards.greenhouse.io/acme/jobs/123") == "greenhouse"
    assert detect_ats("https://boards.greenhouse.io/acme/jobs/123?gh_jid=1") == "greenhouse"
    assert detect_ats("https://jobs.lever.co/acme/abc-123/apply") == "lever"
    assert detect_ats("https://jobs.ashbyhq.com/commure/faeeff7f/application?jr_id=1") == "ashby"
    assert detect_ats("https://acme.wd1.myworkdayjobs.com/External/job/X_R-1") == "workday"
    assert detect_ats("https://careers.acme.com/job/1") == "other"


def test_greenhouse_embed_on_company_site():
    assert detect_ats("https://stripe.com/jobs/listing/x/123?gh_jid=123") == "greenhouse"


def test_needs_account():
    assert needs_account("workday")
    assert needs_account("other") is False
    assert not needs_account("ashby")


def test_known_company_portals_need_account():
    assert detect_ats("https://jobs.apple.com/en-us/details/200") == "apple"
    assert needs_account("apple")
    assert (
        detect_ats("https://www.google.com/about/careers/applications/jobs/results/1") == "google"
    )
    assert detect_ats("https://www.metacareers.com/jobs/1") == "meta"
    assert detect_ats("https://jobs.careers.microsoft.com/global/en/job/1") == "microsoft"
