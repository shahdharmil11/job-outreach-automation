# job-outreach-automation

Pipeline for targeted job outreach. Goal: turn fresh job openings into personal emails to the right people, with my resume attached and follow-ups.

Stages:

1. **Jobright roles**: collect last-24h and liked roles.
2. **Company research**: find and rank the hiring managers, recruiters, alumni and team members for the exact role, with a note for each.
3. **Email pattern discovery**: at most 2 paid lookups per company to confirm its email format.
4. **LinkedIn notes**: copied and sent by hand from the company page. The app never opens LinkedIn, because LinkedIn restricts accounts driven by automation.
5. **Email sending**: resume PDF from several personal Gmail accounts, with follow-ups from the same sender.

## Data layer

`src/job_outreach/models.py` (validated entities), `store.py` (SQLite `Repo`, all rules enforced),
`mcp_server.py` (`outreach-db` MCP server, registered in `.mcp.json`). The DB is `data/outreach.db`
(git-ignored, override with `OUTREACH_DB`). Upserts merge and never overwrite with empty values;
message status moves only draft -> approved -> sent via `transition_message`; the paid-lookup
ledger is append-only.

## Collect roles

The **Roles** screen's *Collect roles* button opens your Recommended and Liked lists on Jobright in the
app's own Chrome window (profile `data/chrome-profile`, debug port 9333 on this Mac only) and keeps the
job list the page loads. It is plain Python (`src/job_outreach/browser/`, `roles/jobright.py`), so it
uses no Claude usage. Your filters on Jobright decide what comes in. Roles are scored from title, level,
location and Jobright's match. Keep/Skip only change `status`; re-collecting never resets it.

## Research (who to message, in what order, with what note)

`/research <domain>` (button on Companies) reads the open role's requirements, the people Jobright links
to it and up to two RocketReach people searches, then stores up to 15 ranked people, each with a
LinkedIn note of at most 300 characters about that role. Facts about you come only from
`data/profile.md` (git-ignored), so keep it current. People searches cost no credits, but the free plan
has 50 a month; a hook meters them (12 a day, 50 in 30 days, `data/people-search.db`).

The company page shows the role, a short brief and each person with **Copy note**, **Open profile**,
**Save edits** and **I sent it**.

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
The template field `{note}` is the researched note without greeting and sign-off. An address comes from a
lookup, or is derived once the company's pattern is confirmed. No button starts `/send` (LinkedIn through
Claude in Chrome); it stays a terminal-only command because it puts the LinkedIn account at risk.

## Daily run and plugin

**Run daily pipeline** (Today) runs `collect-roles`, then `research` and `find-pattern` for the best
3 companies that still need them (`src/job_outreach/daily/`), then writes drafts and due follow-ups.
It never approves or sends and stops starting steps at its $40 run budget. Today also summarizes what
needs you. While `/collect-roles` runs, a hook keeps Chrome on jobright.ai. The same commands, skills,
hooks and MCP servers are packaged as a Claude Code plugin in `plugin/` (regenerate with
`uv run python -m job_outreach.plugin`). First-time setup for your Mac: see [SETUP.md](SETUP.md).
