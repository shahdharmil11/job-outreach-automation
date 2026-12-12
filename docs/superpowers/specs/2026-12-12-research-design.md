# Workstream E: LinkedIn/web research (design + plan)

Approved by the coordinator brief (all product decisions made in the plan doc). Size: a project, written short.

## Intent
`/research <domain>` finds, per company, the hiring manager, team members, recruiters and Dharmil's own
connections via Chrome DevTools MCP in his signed-in Chrome, and records them as `Person` rows.
Companies and Contacts screens show and triage the results.

## Anti-goals
No clicking, typing, inviting or messaging on LinkedIn (read-only: navigate, snapshot, wait). No logins,
CAPTCHAs or paid lookups here (workstream C owns patterns). No writes except through Repo / MCP.

## Approaches
1. Agent scrapes and calls `upsert_person` directly. Simple, but Sonnet must get names, ids, types and caps right every time.
2. **Chosen:** the agent only *reads pages*; deterministic Python normalises and validates (`research.people`), enforces
   per-company cap and a LinkedIn page-view budget (`research.guard`), exposed as a small `research` MCP server
   (`views_remaining`, `reserve_views`, `research_context`, `record_contacts`). Agent judgment is limited to reading snapshots.
3. A Playwright scraper in Python. Rejected: Dharmil wants Claude Code + Chrome DevTools MCP, and a scraper is brittle.

## Design
- `research/people.py`: `linkedin_id_from_url`, `split_name`, `classify_title`, `normalize_finding`.
- `research/guard.py`: `ViewGuard` (sqlite `data/research.db`), my call: 60 page views/day, 250/week (separate from the
  15/day invite cap in the plan, which belongs to sending). `reserve(n)` grants up to what remains.
- `research/mcp_server.py`: `record_contacts(company, people)` upserts the Company if missing, caps at 10 people per
  company (priority hiring_manager > recruiter > team_member > alum > connection), returns accepted/rejected with reasons.
- `.claude/commands/research.md` (the slash command), `.mcp.json` gains `chrome-devtools` (`--autoConnect`) and `research`.
  The `research` CommandSpec allows only read-only chrome-devtools tools plus outreach-db and research tools.
- Web: `/companies` (+ `/companies/{domain}`) and `/contacts` backed by Repo; Research button posts to `/runs`;
  approve/skip posts update `Person.status`. Routes live in `web/research_routes.py`, hooked with one call in `create_app`.

## Left to later
Email addresses and patterns (C), outbox (F), mutual-connection depth beyond what a profile shows.
