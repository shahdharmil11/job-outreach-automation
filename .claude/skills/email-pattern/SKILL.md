---
name: email-pattern
description: Learn a company's email pattern from free sources first, then at most 2 paid lookup credits, and save it. Use for /find-pattern <domain>.
---

Goal: save a company's email pattern (`{first}.{last}`, `{f}{last}`, ...) on the Company with as few paid credits as possible. Never type a password, solve a CAPTCHA or create an account.

Tools: `email-patterns` MCP (`lookup_allowed`, `record_samples`, `guess_address`) and `outreach-db` MCP (`get_company`, `log_lookup`, `list_people`).

1. **Cache.** `get_company(domain)`. If `status` is `confirmed`, report the pattern and STOP. No lookups.
2. **Free samples.** Collect real work addresses (first, last, email at this exact domain) from what we already hold: `list_people` for the company plus any addresses on the careers page, engineering blog, GitHub commits, press releases, or the company's LinkedIn research notes. Never use gmail-style or generic mailboxes (info@, jobs@).
3. `record_samples(domain, company_name, samples)`. If the result is `confirmed` (2+ agreeing samples), STOP.
4. **Paid lookup, only now, only if still not confirmed.** Before EACH call run `lookup_allowed(domain)`; if `allowed` is false, stop and report why. Order: Hunter domain search (it returns the pattern and sample emails), then Apollo or RocketReach. Cap: 2 credits per company, 10 per day (a hook enforces this too). Spend is logged automatically by a PostToolUse hook; do NOT call `log_lookup` for these (it would double-count).
5. Feed any real addresses a lookup returns into `record_samples`. If a provider states the pattern outright and it agrees with the samples, `upsert_company` with `email_pattern`, `pattern_source: "provider"`, `pattern_confidence`, and `status: "confirmed"`.
6. Report: domain, pattern, status, evidence count, mx_ok, credits spent. Do not guess addresses for people unless status is `confirmed`; `guess_address` gives a candidate otherwise labelled a guess.
