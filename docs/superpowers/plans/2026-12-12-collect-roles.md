# Collect roles (workstream D) — design and plan

Source of truth: plan doc "Job outreach: scope, UX and 7-day plan" (all decisions decided).

Scope: pull Jobright roles (last 24 h + liked) into the outreach DB, and a Roles screen to keep or
skip them. Out of scope: research (E), email patterns (C), sending (F), the navigation-allowlist hook
(G), Settings screen (F; targeting defaults live in `roles/scoring.py` until then).

Approaches considered:
1. Agent calls `upsert_role` per role. Rejected: the model would do domain/date/level cleanup,
   which is non-deterministic and costs tokens on every role.
2. Agent dumps the raw fields it sees into one `ingest_roles` MCP call; pure Python normalizes,
   filters, scores and upserts. **Chosen**: the agent's job shrinks to "read the page", and everything
   else is unit-tested.
3. Scrape Jobright's HTTP API directly. Rejected: needs cookies/tokens; the rule is signed-in Chrome only.

Calls made (autonomous):
- `roles/` package: `normalize.py` (raw -> Role fields), `scoring.py` (score + reason, defaults from
  the plan's decision 9), `ingest.py` (batch, per-item errors, never overwrites status/liked=True).
- `ingest_roles` is added to the existing `outreach-db` server; all writes still go through `Repo`.
- Chrome DevTools MCP is registered in `.mcp.json` with `--autoConnect` (Chrome 144+, remote
  debugging enabled once at chrome://inspect/#remote-debugging).
- `/collect-roles` is a project slash command delegating to the `jobright-collect` skill; its
  allowed tools are the DevTools server plus `ingest_roles`/`list_roles` only.
- Roles screen reads `Repo` directly; Keep/Skip are POSTs that upsert `status`. The app takes an
  optional `repo` so existing tests keep working.
- Stale rule: a role with a known `posted_at` older than 24 h is dropped unless liked.
- Unverified until Dharmil's Chrome is attached: Jobright's page structure. The skill tells the
  agent to read the visible job cards and fall back to screenshots; `ingest_roles` reports rejects.

Tasks (TDD): normalize -> scoring -> ingest -> MCP tool -> command registry + skill files -> Roles screen.
