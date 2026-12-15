# SETUP.md: first-time checklist (Mac)

Do these once, top to bottom. Each step says how to check it worked. Nothing here is committed:
tokens, keys and your resume stay on your Mac in git-ignored folders (`secrets/`, `data/`, `.env`).

## 1. Tools
- [ ] `brew install uv node` (Python 3.11+ comes with uv, Node is for the Chrome DevTools MCP).
- [ ] `git clone https://github.com/shahdharmil11/job-outreach-automation && cd job-outreach-automation && uv sync`
- [ ] Check: `uv run pytest -q` passes.

## 2. Claude Code login
- [ ] Install Claude Code and run `claude` once; sign in with your own account (browser login, done by you).
- [ ] Check: `claude -p "say ok" --model sonnet` prints `ok`. The app runs every button as `claude -p` under this login.

## 3. The app's own Chrome window (Jobright)
- [ ] Start the app once (step 7). It opens a separate Chrome window with its own profile in `data/chrome-profile`.
- [ ] Sign in to **jobright.ai** there yourself, and set your filters on its Recommended page. Do not sign in to LinkedIn in that window; the app never needs it.
- [ ] Check: **Collect roles** on the Roles screen reports how many roles it read.
- [ ] Write `data/profile.md`: short, true facts about you (job, results with numbers, schools, skills). Notes may only use what is in it.

## 4. Gmail sending (one set per sender account)
For each personal Gmail you want to send from:
- [ ] In Google Cloud console create a project, enable the **Gmail API**, set up the OAuth consent screen (External, add the Gmail as a test user) and create an **OAuth client ID (Desktop app)**.
- [ ] Authorize the scopes `https://www.googleapis.com/auth/gmail.send` and `https://www.googleapis.com/auth/gmail.readonly` once (OAuth Playground with your own client works) and keep the **refresh token**.
- [ ] Save `secrets/gmail/<sender-id>.json` (the `<sender-id>` is the id you give the account in Settings):
  `{"client_id": "...", "client_secret": "...", "refresh_token": "..."}`
- [ ] Check: Outbox shows the sender with its cap. Nothing sends until you approve a message there.

## 5. Settings screen (http://127.0.0.1:8000/settings)
- [ ] Add each sender (id, Gmail address, display name, start date; the first week is capped low on purpose).
- [ ] **Resume PDF path**: absolute path to your resume PDF on this Mac (outside the repo, never committed).
- [ ] Replace every `[[EDIT ME]]` in the email subject/body, follow-up and LinkedIn note. A draft that still contains one cannot be approved.
- [ ] Sample email to start from (edit freely; `{first}`, `{company}`, `{role_title}`, `{note}`, `{why}`, `{signature}` are filled in per contact):

  ```
  Subject: {role_title} at {company}

  Hi {first},

  I'm [[EDIT ME: one line on who you are]]. I saw {company} is hiring for {role_title} and
  {why}. [[EDIT ME: one concrete proof point]]. My resume is attached.

  Would you be open to a short chat, or pointing me to the right person?

  {signature}
  ```

## 6. Connect Hunter (only to learn each company's email pattern)
- [ ] `claude mcp add --transport http Hunter https://mcp.hunter.io/mcp --scope user`, then run `/mcp` inside `claude` and sign in to Hunter in the browser yourself. The server must be named exactly `Hunter` (the budget hook matches that name).
- [ ] Connect **RocketReach** on claude.ai (Settings, Connectors). Research needs its people search (free, 50 a month); lookups are used only after free sources and Hunter. Apollo's free plan allows neither, so it is not used.
- [ ] Budget enforced by hook: at most 2 credits per company and 10 per day.

## 7. Start the app
- [ ] `uv run job-outreach-web` and open http://127.0.0.1:8000 (add `--fake` to try everything without spending usage or sending anything).
- [ ] Press **Run daily pipeline** on Today. It collects roles, researches the best 3 companies, learns email patterns and writes drafts. It never sends.
- [ ] Then: Companies (copy each note, open the profile, send it, press **I sent it**), Contacts (approve people for email), Outbox (approve email drafts, send within caps).

## Optional: use the same tools as a Claude Code plugin
The repo also ships a plugin (commands `/daily`, `/collect-roles`, `/research`, `/find-pattern`, `/send`, `/draft`, the two skills, the budget and safety hooks, and the MCP servers).
- [ ] `export JOB_OUTREACH_HOME="$HOME/path/to/job-outreach-automation"` (put it in your shell profile). Hooks refuse to run without it.
- [ ] In `claude`: `/plugin marketplace add $JOB_OUTREACH_HOME` then `/plugin install job-outreach@job-outreach-local`.
- [ ] Use the plugin from other folders. Inside this repo the project's own `.claude/` already provides the same hooks, so enabling the plugin there would count every budget twice.
- [ ] After changing anything in `.claude/` or `.mcp.json`, run `uv run python -m job_outreach.plugin` and commit the result (a test checks it).

## Known limits
- Collecting depends on the JSON Jobright's page loads; if they change it, the run says it found no roles.
- `claude --chrome` sending on LinkedIn has never been tried against the real site and risks a restriction. No button starts it.
