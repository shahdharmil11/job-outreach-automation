# Mass apply to Jobright roles: plan

Goal: apply to every last-24h Jobright role (Dharmil's saved filters) fast, with his
resume and saved answers, and log each outcome to the tracker's Applications tab.

## Approach

Tsenta (YC) is closed source, so we copy its idea, not its code: one deterministic
filler per application system, saved answers for common questions, and AI only for
free-text essays. No reverse engineering of third-party extensions.

1. **Role list** comes from Jobright in Dharmil's signed-in Chrome (read only). Each
   role carries its original apply URL.
2. **Plan** (pure Python, `apply/plan.py`): per role decide `apply` or a skip reason:
   Amazon-family cooldown, already in Applications, or an application system that needs
   an account (Workday, Oracle, Apple, Google, Meta, Microsoft, Tesla, iCIMS, Taleo...).
3. **Answers** (pure Python, `apply/answers.py`): match a form question (label, type,
   options) to an answer from the profile + the sheet's Answers tab. Unknown required
   questions are never guessed: the role is held as "Needs you" with the question text.
   EEO fields are left blank when optional; when required, "Needs you".
4. **Fill** (edge, `apply/fill.py`): Playwright opens the apply URL, reads every field,
   fills matches, attaches the resume PDF with `set_input_files`, and either stops
   (dry run: screenshot) or submits and waits for the confirmation text.
   Adapters: Greenhouse, Lever, Ashby (most of the list). Anything else: "Needs you".
5. **Journal** (`data/applications.jsonl`, git-ignored): one line per role with status,
   ATS, URL and notes. Claude copies it to the sheet (never blank over existing cells).

## Guardrails

- Never sign in, create accounts, solve CAPTCHAs, or type emailed codes: if a form shows
  one, the role becomes "Needs you" / "Needs login".
- Profile (name, phone, links) and resume live in git-ignored `data/`.
- Dry run first; submit only after Dharmil OKs one filled form.

## Tasks (TDD)

1. `apply/ats.py`: detect application system from URL; login-required set.
2. `apply/answers.py`: question to answer matcher.
3. `apply/plan.py`: skip rules + dedupe against existing Applications rows.
4. `apply/fill.py` + CLI `job-outreach-apply`: Playwright adapters (Greenhouse, Lever, Ashby).
