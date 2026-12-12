# job-outreach-automation

Pipeline for targeted job outreach. Goal: turn fresh job openings into personal emails to the right people, with my resume attached and follow-ups.

Planned stages (nothing built yet; this repo currently holds only the dev foundation):

1. **Jobright roles**: collect last-24h and liked roles.
2. **LinkedIn research**: find hiring managers and team members per company.
3. **Email pattern discovery**: a few paid lookups (Apollo, RocketReach, Hunter) only to confirm each company's email format.
4. **Per-company contact lists**: fixed schema, tracked in the "LinkedIn Outreach Tracker" Google Sheet.
5. **Email sending**: resume PDF from several personal Gmail accounts, with follow-ups from the same sender.

## Data layer

`src/job_outreach/models.py` (validated entities), `store.py` (SQLite `Repo`, all rules enforced),
`mcp_server.py` (`outreach-db` MCP server, registered in `.mcp.json`). The DB is `data/outreach.db`
(git-ignored, override with `OUTREACH_DB`). Upserts merge and never overwrite with empty values;
message status moves only draft -> approved -> sent via `transition_message`; the paid-lookup
ledger is append-only.

## Collect roles

The **Roles** screen's *Collect roles* button runs `/collect-roles` (skill `jobright-collect`): Claude
reads Jobright's "Past 24 hours" and "Liked" lists in your signed-in Chrome through the Chrome
DevTools MCP and sends the raw fields to the `ingest_roles` tool, which cleans, filters, scores
and saves them (`src/job_outreach/roles/`). One-time setup: Chrome 144+, open
`chrome://inspect/#remote-debugging` and enable remote debugging. Keep/Skip on the Roles screen
only change `status`; re-collecting never resets it.

## Research (hiring managers, team, connections)

`/research <domain>` (button on Companies) reads LinkedIn through Chrome DevTools MCP in your signed-in
Chrome (Chrome 144+, enable remote debugging at `chrome://inspect/#remote-debugging`). It is read-only
(no clicks or typing), reserves each page view from a budget (60/day, 250/week, `research` MCP,
`data/research.db`) and stores up to 10 people per company via `record_contacts`. Triage them on Contacts.

## Dev setup

```
uv sync
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

Secrets go in `.env` (see `.env.example`); it is git-ignored. See `CLAUDE.md` for working rules.

## Run the app (local)

```
uv run job-outreach-web --fake   # scripted fake agent, spends no usage
uv run job-outreach-web          # real: each button runs `claude -p` under your own login
```

Open http://127.0.0.1:8000. Buttons enqueue runs from a fixed command registry
(`src/job_outreach/runs/commands.py`); one worker runs them one at a time and streams events to
the Runs screen. Run history lives in `data/runs.db` (git-ignored).

## Outbox and sending
Run `uv run job-outreach-web` (add `--fake` to send nothing). Setup lives on the **Settings** screen:
sender Gmail accounts, resume PDF path, email and LinkedIn templates (replace every `[[EDIT ME]]`).
Each sender needs `secrets/gmail/<id>.json` with `client_id`, `client_secret`, `refresh_token`
(scopes `gmail.send`, `gmail.readonly`); it is git-ignored. Flow: approve contacts, **Create drafts**,
edit and **Approve** each draft, then **Send approved emails** (window, caps and approvals enforced).
LinkedIn rows are sent by the `/send` button through Claude in Chrome, approved rows only.

## Daily run and plugin

**Run daily pipeline** (Today) runs `collect-roles`, then `research` and `find-pattern` for the best
5 companies that still need them (`src/job_outreach/daily/`), then writes drafts and due follow-ups.
It never approves or sends and stops starting steps at its $15 run budget. Today also summarizes what
needs you. While `/collect-roles` runs, a hook keeps Chrome on jobright.ai. The same commands, skills,
hooks and MCP servers are packaged as a Claude Code plugin in `plugin/` (regenerate with
`uv run python -m job_outreach.plugin`). First-time setup for your Mac: see [SETUP.md](SETUP.md).
