from job_outreach.apply.answers import Profile, match_answer

PROFILE = Profile(
    first_name="Ada",
    last_name="Lovelace",
    email="ada@example.com",
    phone="+1 555 0100",
    linkedin="https://www.linkedin.com/in/ada",
    location="New York, NY",
    github="https://github.com/ada",
    website="",
)


def ans(label, kind="text", options=(), required=True):
    return match_answer(label, kind, list(options), PROFILE, required=required)


def test_identity_fields():
    assert ans("First Name") == "Ada"
    assert ans("Last name") == "Lovelace"
    assert ans("Full Name") == "Ada Lovelace"
    assert ans("Email") == "ada@example.com"
    assert ans("Phone") == "+1 555 0100"
    assert ans("LinkedIn URL") == "https://www.linkedin.com/in/ada"
    assert ans("LinkedIn Profile") == "https://www.linkedin.com/in/ada"
    assert ans("GitHub") == "https://github.com/ada"


def test_empty_profile_value_is_unknown():
    assert ans("Website", required=False) is None


def test_sponsorship_is_no():
    q = "Will you now or in the future require sponsorship to work in the US?"
    assert ans(q, "radio", ["Yes", "No"]) == "No"
    q2 = "Do you require visa sponsorship?"
    assert ans(q2, "select", ["Yes, I will", "No, I will not"]) == "No, I will not"


def test_relocate_travel_onsite():
    assert ans("Are you willing to relocate?", "radio", ["Yes", "No"]) == "Yes"
    assert ans("Are you open to travel up to 25%?", "radio", ["Yes", "No"]) == "Yes"
    assert ans("Are you able to work onsite 5 days a week?", "radio", ["Yes", "No"]) == "Yes"


def test_how_did_you_hear():
    assert (
        ans("How did you hear about us?", "select", ["Referral", "LinkedIn", "Other"]) == "LinkedIn"
    )
    assert ans("How did you hear about this job?") == "LinkedIn"


def test_salary_and_start():
    assert ans("What are your salary expectations?") == "190000"
    assert ans("When can you start?") == "Immediately"


def test_eeo_left_blank_when_optional_and_unknown_when_required():
    assert ans("Gender", "select", ["Male", "Female", "Decline"], required=False) is None
    assert ans("Race/Ethnicity", "select", ["A", "B"], required=True) is None
    assert ans("Veteran status", "select", ["I am not", "Decline"], required=False) is None


def test_unknown_question_returns_none():
    assert ans("Describe your experience with Encompass LOS") is None


def test_worked_here_before_defaults_no():
    assert ans("Have you previously worked at Acme?", "radio", ["Yes", "No"]) == "No"


def test_option_pick_is_case_insensitive_prefix():
    assert ans("Willing to relocate?", "select", ["yes - anywhere", "no"]) == "yes - anywhere"


def test_no_option_match_returns_none():
    assert ans("Willing to relocate?", "select", ["Maybe"]) is None


def test_country_school_degree():
    assert ans("Country") == "United States"
    assert ans("Country*", "combobox", ["Canada", "United States", "India"]) == "United States"
    p = Profile(**{**PROFILE.__dict__, "school": "Northeastern University", "degree": "Master's"})
    assert match_answer("School", "text", [], p) == "Northeastern University"
    assert match_answer("Highest degree", "select", ["Bachelor's", "Master's"], p) == "Master's"


def test_override_wins():
    over = {"why do you want to join acme?": "Because."}
    assert (
        match_answer("Why do you want to join Acme?*", "textarea", [], PROFILE, overrides=over)
        == "Because."
    )


def test_combobox_location_and_work_from():
    assert ans("Location (City)*", "combobox") == "New York, NY"
    assert ans("From where do you intend to work? *") == "New York, NY"
