# Daily run, Today summary, plugin (workstream G)

Decided autonomously from the plan doc; Dharmil asked for no review round.

## Intent
One click each morning: fresh roles, contacts and email patterns for the best companies, and drafts
waiting for approval. Nothing is sent without his approval in the app.

## Goals / non-goals / anti-goals
- Goals: `Run daily pipeline` button; Today screen says what needs him; commands, skills, hooks and MCP
  servers installable as one Claude Code plugin; Chrome limited to jobright.ai while collecting; SETUP.md.
- Non-goals: scheduling (he presses the button), sheet export, cloud.
- Anti-goals: a daily run that can send, approve, or spend more than its caps.

## Approaches
1. One `claude -p /daily` that orchestrates by itself. Rejected: non-deterministic, long context cost,
   one failure can derail every step, tool allow-list would have to be the union of all steps.
2. A Python driver (`DailyRunner`) that runs ordinary child runs (collect, then research and find-pattern
   per planned company) each with its own allow-list and budget, then a pure-Python draft step. Chosen:
   cheap, deterministic, testable; `DAILY_STEPS` does not contain `send`, so it cannot send.
3. Cron/scheduler. Rejected for now (local app, he presses the button).

## Decisions
- Plan (`daily/plan.py`): open roles (new/kept, score > 0), best role score per company, top 5 companies
  that still need research (no contacts) or a pattern (not confirmed). Planned after collection.
- Folding: children log under the daily run id; their result lines are summed into one result (cost,
  turns); a failing step is reported and the rest continue; all steps failing marks the run failed;
  steps stop starting once total cost reaches the $15 run budget; Stop stops the whole pipeline.
- Hook `roles/hook.py`: the runner sets OUTREACH_COMMAND; for `collect-roles` Chrome navigation must be
  https on jobright.ai (no ports, userinfo, lookalikes), reload/back/forward allowed. Interactive use
  without the variable is unrestricted. Clicks are not covered (skill rules).
- Plugin generated from `.claude/` and `.mcp.json` (`python -m job_outreach.plugin`), hooks fail closed
  without JOB_OUTREACH_HOME, committed output is checked by a test. Enabling it inside this repo would
  double-count hooks; SETUP.md says so.
- `/daily` slash command (terminal) skips drafting: drafts are created by the app or the Outbox button
  (adding a draft tool to the `outbox` MCP would widen what Claude in Chrome can call).

## Review findings addressed (Opus pass)
- Host check is a strict regex and URLs with backslash, whitespace or control characters are refused.
- `evaluate_script` is hooked while collecting: scripts that navigate or send data are refused.
- Plugin hooks exit 2 when JOB_OUTREACH_HOME is unset (a failed `${VAR:?}` exits 1 and would let the call through).
- Daily run emits a result with the cost so far on Stop; a step is skipped if it could overshoot $15.
- Residual: `click` and `select_page` are not URL-checked; running `/collect-roles` outside the app has no fence.
