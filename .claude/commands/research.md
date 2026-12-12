---
description: Find hiring managers, team members, recruiters and my connections at one company (read-only LinkedIn research)
argument-hint: <company-domain>
---

Research the company with domain `$ARGUMENTS` and store who to contact. Use Chrome DevTools MCP in my signed-in Chrome. Be deterministic and cheap.

## Rules (hard)
- LinkedIn is read-only: navigate, wait and take snapshots only; never click, type, send invites or messages. Never log in, solve a CAPTCHA or enter a code; if LinkedIn shows a login wall, CAPTCHA or "unusual activity" page, stop and report it.
- Before opening ANY linkedin.com page, call `reserve_views` (n = pages you are about to open, at most 5 at a time). If it grants fewer than asked, open only that many; if it grants 0, stop and say the budget is spent.
- Write only via `record_contacts`. No emails, no paid lookups (that is /find-pattern).
- Total budget for this run: at most 12 LinkedIn pages. Keep to the first page of any search.

## Steps
1. `research_context` for the domain. If `slots_left` is 0, report that and stop. Use `list_roles` to see the open roles for this company (titles and teams to target).
2. Company: web-search `<name> site:linkedin.com/company` once to get the company LinkedIn URL; capture the exact company name.
3. People search (reserve first), one page each, using URL navigation:
   - Hiring managers and team: `https://www.linkedin.com/search/results/people/?keywords=<company name> engineering manager <team from the role>`
   - Recruiters: `https://www.linkedin.com/search/results/people/?keywords=<company name> technical recruiter`
   - My connections: add `&network=%5B%22F%22%5D` (1st-degree) to a keywords search for the company.
4. From each snapshot read ONLY people currently at this company: name, headline/title, profile URL (linkedin.com/in/...), connection degree (1st/2nd/3rd), and a short `why` (e.g. "manages Payments infra, matches the role team"). Skip anyone whose current company is not clearly this one.
5. Call `record_contacts` once with `company` {domain, name, linkedin_url} and all people. Read `rejected` and fix only entries that were your mistake.
6. Reply with 3 lines: people stored by type, pages used, anything blocked.
