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

## 3. Chrome remote debugging (roles and LinkedIn research)
- [ ] Use Chrome 144 or newer, signed in to **jobright.ai** and **linkedin.com** yourself (the app never logs in for you).
- [ ] Open `chrome://inspect/#remote-debugging` and turn remote debugging on. Chrome asks you to allow each new connection; click Allow.
- [ ] Check: run **Collect roles** on the Today screen. Jobright must be signed in; if not, the run reports "Jobright is signed out".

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
- [ ] Sample email to start from (edit freely; `{first}`, `{company}`, `{role_title}`, `{why}`, `{signature}` are filled in per contact):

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
- [ ] Optional: connect Apollo or RocketReach the same way; they are only used after free sources and Hunter.
- [ ] Budget enforced by hook: at most 2 credits per company and 10 per day.

## 7. Start the app
- [ ] `uv run job-outreach-web` and open http://127.0.0.1:8000 (add `--fake` to try everything without spending usage or sending anything).
- [ ] Press **Run daily pipeline** on Today. It collects roles, researches the best 5 companies, learns email patterns and writes drafts. It never sends.
- [ ] Then: Roles (keep/skip), Contacts (approve people), Outbox (approve drafts, send within caps).

## Optional: use the same tools as a Claude Code plugin
The repo also ships a plugin (commands `/daily`, `/collect-roles`, `/research`, `/find-pattern`, `/send`, `/draft`, the two skills, the budget and safety hooks, and the MCP servers).
- [ ] `export JOB_OUTREACH_HOME="$HOME/path/to/job-outreach-automation"` (put it in your shell profile). Hooks refuse to run without it.
- [ ] In `claude`: `/plugin marketplace add $JOB_OUTREACH_HOME` then `/plugin install job-outreach@job-outreach-local`.
- [ ] Use the plugin from other folders. Inside this repo the project's own `.claude/` already provides the same hooks, so enabling the plugin there would count every budget twice.
- [ ] After changing anything in `.claude/` or `.mcp.json`, run `uv run python -m job_outreach.plugin` and commit the result (a test checks it).

## Known limits
- Jobright's page layout and `claude --chrome` sending have not been exercised against the real sites yet; the first real runs may need small tweaks to the skill text.
- While `/collect-roles` runs, a hook only lets Chrome navigate to jobright.ai. Clicks on the page are covered by the skill's "never click Apply/Like/Hide" rule, not by the hook.
