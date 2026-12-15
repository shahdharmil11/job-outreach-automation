"""Turn form fields into fill actions plus the required questions we cannot answer."""

from __future__ import annotations

from dataclasses import dataclass, field

from job_outreach.apply.answers import Profile, match_answer


@dataclass(frozen=True)
class Field:
    idx: int
    label: str
    kind: str  # text | email | tel | url | textarea | file | radio | select | combobox | checkbox
    options: list[str]
    required: bool


@dataclass
class Resolution:
    fills: list[tuple[int, str]] = field(default_factory=list)
    files: list[int] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.missing


def resolve(
    fields: list[Field], profile: Profile, overrides: dict[str, str] | None = None
) -> Resolution:
    r = Resolution()
    for f in fields:
        if f.kind == "file":
            low = f.label.lower()
            if "resume" in low or "cv" in low:
                r.files.append(f.idx)
            elif f.required:
                r.missing.append(f.label)  # e.g. a required cover letter: flag, never fake
            continue
        value = match_answer(
            f.label, f.kind, f.options, profile, required=f.required, overrides=overrides
        )
        if value:
            r.fills.append((f.idx, value))
        elif f.required:
            r.missing.append(f.label)
    return r
