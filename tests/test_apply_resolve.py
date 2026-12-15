from job_outreach.apply.answers import Profile
from job_outreach.apply.resolve import Field, resolve

P = Profile("Ada", "L", "a@x.com", "1", "https://li/ada", "NY")


def test_resolve_splits_known_unknown_and_files():
    fields = [
        Field(0, "First Name*", "text", [], True),
        Field(1, "Resume/CV*", "file", [], True),
        Field(2, "Why us?*", "textarea", [], True),
        Field(3, "Gender", "combobox", ["M", "F"], False),
        Field(4, "Fun fact", "text", [], False),
    ]
    r = resolve(fields, P)
    assert r.fills == [(0, "Ada")]
    assert r.files == [1]
    assert r.missing == ["Why us?*"]
    assert r.ok is False


def test_resolve_ok_when_all_required_known():
    r = resolve([Field(0, "Email", "email", [], True)], P)
    assert r.ok and r.fills == [(0, "a@x.com")]
