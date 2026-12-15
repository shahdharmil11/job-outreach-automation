---
name: email-pattern
description: Learn a company's email pattern from free sources first, then at most 2 paid lookup credits, and save it. Use for /find-pattern <domain>.
---

Goal: save a company's email pattern (`{first}.{last}`, `{f}{last}`, ...) on the Company with as few paid credits as possible. Never type a password, solve a CAPTCHA or create an account.

Tools: `email-patterns` MCP (`lookup_allowed`, `record_samples`, `guess_address`) and `outreach-db` MCP (`get_company`, `log_lookup`, `list_people`).

1. **Cache.** `get_company(domain)`. If `status` is `confirmed`, report the pattern and STOP. No lookups.
2. **Free samples.** Collect real work addresses (first, last, email at this exact domain) from what we already hold: `list_people` for the company plus any addresses on the careers page, engineering blog, GitHub commits, press releases, or a web search such as `"@<domain>" email`. Never open linkedin.com. Never use gmail-style or generic mailboxes (info@, jobs@).
3. `record_samples(domain, company_name, samples)`. If the result is `confirmed` (2+ agreeing samples), STOP.
4. **Published format.** Web search `<company> email format` and note the most common format that RocketReach, LeadIQ or a similar site publishes for this exact domain. It is a hint, never enough alone.
5. **Paid lookup, only now, only if still not confirmed.** Before EACH call run `lookup_allowed(domain)`; if `allowed` is false, stop and report why. Use Hunter domain search if a Hunter tool exists (it returns the pattern and sample emails). Otherwise RocketReach `person_lookup` with `linkedin_url` of one stored person who has a plain two-part name, plus `metadata: {"company_domain": "<domain>"}` (the budget hook needs it). If it answers `pending`, call `check_person_status` with the profile id (free). Cap: 2 credits per company, 10 per day (a hook enforces this too). Spend is logged automatically by a PostToolUse hook; do NOT call `log_lookup` for these (it would double-count).
6. Feed any real address at this domain into `record_samples`. One real address that agrees with the format published in step 4 (or stated by Hunter) is enough: `upsert_company` with `email_pattern`, `pattern_source: "provider"`, `pattern_confidence` 0.8 and `status: "confirmed"`, and STOP. Only if they disagree, or nothing is published, use the second lookup on another person.
7. If a looked-up person is in `list_people` and the provider marked the address valid, save it with `upsert_email`: `person_id` (their `linkedin_id`), `address`, `origin: "lookup"`, `verified_by` (the provider), `status: "verified"`. It can then be used even when the company's pattern is not confirmed.
8. Report: domain, pattern, status, evidence count, mx_ok, credits spent. Do not guess addresses for people unless status is `confirmed`; the app derives them itself once it is.
