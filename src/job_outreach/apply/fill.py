"""Playwright edge: read an application form, fill it, attach the resume, optionally submit.

Supports Greenhouse (job-boards), Lever and Ashby. Never signs in or solves CAPTCHAs.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from job_outreach.apply.answers import Profile
from job_outreach.apply.resolve import Field, Resolution, resolve

# Question containers per ATS. Each must hold one question's label and its controls.
_CONTAINERS = {
    "ashby": ".ashby-application-form-field-entry, fieldset",
    "greenhouse": ".field-wrapper, fieldset, div.select__container:not(.field-wrapper *)",
    "lever": "li.application-question",
}

_EXTRACT_JS = (Path(__file__).parent / "extract.js").read_text()

_IS_SET_JS = r"""
(idx) => {
  const box = document.querySelector(`[data-ja-box="${idx}"]`);
  if (!box) return false;
  if (box.querySelector('[aria-pressed=true], input:checked, .select__single-value')) return true;
  const t = box.querySelector(`[data-ja="${idx}"]`);
  return !!(t && 'value' in t && t.value && t.type !== 'checkbox' && t.type !== 'radio');
}
"""

_CONFIRM = re.compile(
    r"thank you for (applying|your application)|application (was )?(submitted|received)|"
    r"we('ve| have) received your application|your application has been",
    re.I,
)
_BLOCKERS = re.compile(r"captcha|verify you are human|verification code|security code", re.I)


@dataclass
class Outcome:
    status: str  # filled | submitted | needs_you | error
    notes: str = ""
    missing: list[str] = field(default_factory=list)
    screenshot: str = ""


def read_fields(page, ats: str) -> list[Field]:
    raw = page.evaluate(_EXTRACT_JS, _CONTAINERS[ats])
    return [Field(r["idx"], r["label"], r["kind"], r["options"], r["required"]) for r in raw]


def _fill_one(page, f: Field, value: str) -> None:
    box = page.locator(f'[data-ja-box="{f.idx}"]')
    tgt = page.locator(f'[data-ja="{f.idx}"]')
    if f.kind == "radio":
        btn = box.get_by_role("button", name=value, exact=True)
        if btn.count():
            btn.first.click()
        else:
            box.get_by_label(value, exact=True).first.check()
    elif f.kind == "checkbox":
        if value.lower().startswith("y"):
            box.locator("input[type=checkbox]").first.check()
    elif f.kind == "select":
        tgt.select_option(label=value)
    elif f.kind == "combobox":
        typed = value.split(",")[0] if re.search(r"location|city", f.label, re.I) else value
        tgt.click(force=True)
        tgt.press_sequentially(typed, delay=40)
        page.wait_for_timeout(1500)
        _pick_option(page, box, value)
    else:
        if "location" in f.label.lower() or "city" in f.label.lower():
            tgt.press_sequentially(value, delay=40)
            page.wait_for_timeout(1200)
            _pick_option(page, box, value, required=False)
        else:
            tgt.fill(value)


_OPT = "[role=option], .select__option, .dropdown-location"


def _pick_option(page, box, value: str, *, required: bool = True) -> None:
    """Click the best menu option: inside the question box first, then a page-level popup."""
    for scope in (box, page.locator("[role=listbox]")):
        opts = scope.locator(_OPT)
        if not opts.count():
            continue
        texts = [t.strip().lower() for t in opts.all_inner_texts()]
        want = value.strip().lower()
        pick = next((i for i, t in enumerate(texts) if t == want), None)
        if pick is None:
            pick = next((i for i, t in enumerate(texts) if t.startswith(want)), 0)
        opts.nth(pick).click()
        return
    if required:
        raise LookupError(f"no menu option for {value!r}")


def apply_once(
    page,
    url: str,
    ats: str,
    profile: Profile,
    resume: Path,
    *,
    submit: bool,
    overrides: dict[str, str] | None = None,
    shot_path: Path | None = None,
) -> Outcome:
    page.goto(url, wait_until="networkidle", timeout=60000)
    if ats == "lever" and not url.rstrip("/").endswith("/apply"):
        page.goto(url.rstrip("/") + "/apply", wait_until="networkidle")
    if ats == "ashby" and "/application" not in url:
        page.goto(url.rstrip("/") + "/application", wait_until="networkidle")
    fields = read_fields(page, ats)
    if not fields:
        return Outcome("needs_you", "no form fields found (closed posting or new layout)")
    res: Resolution = resolve(fields, profile, overrides)
    by_idx = {f.idx: f for f in fields}
    for idx in res.files:
        page.locator(f'[data-ja="{idx}"]').set_input_files(str(resume))
        page.wait_for_timeout(1500)  # Ashby/Greenhouse parse the resume and may prefill
    problems = []
    for idx, value in res.fills:
        try:
            _fill_one(page, by_idx[idx], value)
        except Exception as e:  # noqa: BLE001 - record and keep going; the run log shows it
            problems.append(f"{by_idx[idx].label}: {type(e).__name__}")
    for idx, _ in res.fills:
        f = by_idx[idx]
        if f.kind != "file" and not page.evaluate(_IS_SET_JS, idx):
            problems.append(f"{f.label}: value did not stick")
    if shot_path:
        page.screenshot(path=str(shot_path), full_page=True)
    notes = "; ".join(problems)
    if not res.ok:
        return Outcome("needs_you", notes, res.missing, str(shot_path or ""))
    if problems:
        return Outcome("needs_you", "could not fill: " + notes, [], str(shot_path or ""))
    if not submit:
        return Outcome("filled", notes, [], str(shot_path or ""))
    page.get_by_role("button", name=re.compile(r"submit", re.I)).last.click()
    page.wait_for_timeout(6000)
    body = page.inner_text("body")
    if _CONFIRM.search(body):
        return Outcome("submitted", "confirmation page seen")
    if _BLOCKERS.search(body):
        return Outcome("needs_you", "site asked for a CAPTCHA or emailed code")
    return Outcome("needs_you", "no confirmation seen after submit; check the form")
