import pytest

from job_outreach.patterns import (
    Sample,
    candidate_address,
    infer_pattern,
    normalize_name,
    render,
)


def test_normalize_name_folds_accents_and_punctuation():
    assert normalize_name("José") == "jose"
    assert normalize_name("O'Brien") == "obrien"
    assert normalize_name("Mary-Jane") == "maryjane"
    assert normalize_name(" Smith ") == "smith"


@pytest.mark.parametrize(
    ("pattern", "expected"),
    [
        ("{first}.{last}", "jane.doe"),
        ("{f}{last}", "jdoe"),
        ("{first}", "jane"),
        ("{first}{l}", "janed"),
        ("{first}_{last}", "jane_doe"),
        ("{last}.{first}", "doe.jane"),
    ],
)
def test_render(pattern, expected):
    assert render(pattern, "Jane", "Doe") == expected


def test_candidate_address():
    assert candidate_address("{f}{last}", "Jane", "Doe", "stripe.com") == "jdoe@stripe.com"


def s(first, last, email):
    return Sample(first=first, last=last, email=email)


def test_two_agreeing_samples_confirm():
    r = infer_pattern(
        "acme.com", [s("Jane", "Doe", "jane.doe@acme.com"), s("Bo", "Li", "bo.li@acme.com")]
    )
    assert r.pattern == "{first}.{last}"
    assert r.evidence == 2
    assert r.confidence == 1.0
    assert r.status == "confirmed"


def test_one_sample_is_only_guessed():
    r = infer_pattern("acme.com", [s("Jane", "Doe", "jdoe@acme.com")])
    assert r.pattern == "{f}{last}"
    assert r.evidence == 1
    assert r.status == "guessed"


def test_disagreement_lowers_confidence_and_is_not_confirmed():
    r = infer_pattern(
        "acme.com",
        [
            s("Jane", "Doe", "jane.doe@acme.com"),
            s("Bo", "Li", "bo.li@acme.com"),
            s("Al", "Wu", "awu@acme.com"),
        ],
    )
    assert r.pattern == "{first}.{last}"
    assert r.evidence == 2
    assert r.confidence == pytest.approx(2 / 3)
    assert r.status == "guessed"


def test_ignores_other_domains_generic_mailboxes_and_unmatched():
    r = infer_pattern(
        "acme.com",
        [
            s("Jane", "Doe", "jane.doe@gmail.com"),
            s("Bo", "Li", "info@acme.com"),
            s("Al", "Wu", "zzz@acme.com"),
        ],
    )
    assert r.pattern is None
    assert r.status == "unknown"
    assert r.evidence == 0


def test_ambiguous_single_letter_name_prefers_catalog_order():
    # first == f: "{first}{last}" and "{f}{last}" both match "jdoe" only if first is "j"
    r = infer_pattern("acme.com", [s("J", "Doe", "jdoe@acme.com")])
    assert r.pattern == "{first}{last}"


def test_empty_samples():
    r = infer_pattern("acme.com", [])
    assert (r.pattern, r.status, r.evidence) == (None, "unknown", 0)


def test_duplicate_samples_do_not_inflate_evidence():
    dup = s("Jane", "Doe", "jane.doe@acme.com")
    r = infer_pattern("acme.com", [dup, dup])
    assert r.evidence == 1
    assert r.status == "guessed"
