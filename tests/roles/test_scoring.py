from job_outreach.roles.scoring import Prefs, score_role


def role(**kw):
    base = {
        "title": "Software Engineer, Infrastructure",
        "company": "Stripe",
        "company_domain": "stripe.com",
        "location": "San Francisco, CA",
    }
    base.update(kw)
    return base


def test_good_match_scores_high_with_reason():
    score, reason = score_role(role())
    assert score >= 0.8
    assert "infra" in reason.lower()


def test_range_and_deterministic():
    a = score_role(role(liked=True))
    assert a == score_role(role(liked=True))
    assert 0.0 <= a[0] <= 1.0


def test_senior_penalised():
    base, _ = score_role(role())
    senior, reason = score_role(
        role(title="Senior Software Engineer, Infrastructure", level="senior")
    )
    assert senior < base
    assert "senior" in reason


def test_non_us_penalised():
    base, _ = score_role(role())
    uk, reason = score_role(role(location="London, UK"))
    assert uk < base
    assert "outside the US" in reason


def test_remote_counts_as_us():
    s, _ = score_role(role(location="Remote", remote=True))
    base, _ = score_role(role())
    assert s == base


def test_non_engineering_title_low():
    s, reason = score_role(role(title="Account Executive"))
    assert s < 0.5
    assert "not an engineering title" in reason


def test_liked_bonus():
    plain, _ = score_role(role(title="Software Engineer", location="Austin, TX"))
    liked, reason = score_role(role(title="Software Engineer", location="Austin, TX", liked=True))
    assert liked > plain
    assert "liked" in reason


def test_amazon_companies_excluded_to_zero():
    for name, domain in [
        ("Amazon", "amazon.com"),
        ("AWS", "aws.amazon.com"),
        ("Twitch", "twitch.tv"),
    ]:
        s, reason = score_role(role(company=name, company_domain=domain, liked=True))
        assert s == 0.0
        assert "excluded" in reason


def test_prefs_override():
    prefs = Prefs(excluded_companies=frozenset({"stripe"}))
    assert score_role(role(), prefs)[0] == 0.0


def test_jobright_match_moves_the_score_and_shows_in_the_reason():
    high, reason = score_role(role(match=95))
    low, _ = score_role(role(match=40))
    assert high > low and "95% Jobright match" in reason


def test_his_own_job_title_ranks_first():
    fde, reason = score_role(role(title="Forward Deployed Engineer", match=80))
    other, _ = score_role(role(title="Cloud Engineer", match=80))
    assert fde > other and "same job as now" in reason


def test_roles_limited_by_citizenship_or_clearance_score_zero():
    for text in (
        "Must be a US Person",
        "must be a U.S. citizen",
        "Active TS/SCI",
        "an SF-86 check",
    ):
        score, reason = score_role(role(details=text))
        assert score == 0.0 and "limited to" in reason, text
    assert score_role(role(details="Works with citizens of the US and clear goals"))[0] > 0
