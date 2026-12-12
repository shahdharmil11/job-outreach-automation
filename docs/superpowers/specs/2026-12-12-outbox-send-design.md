# Outbox and sending (workstream F)

Decided autonomously from the plan doc (all ten decisions taken as recommended); no review round.

## Intent
Turn approved contacts into reviewed messages and send them with the least risk of a bad send: nothing
leaves without Dharmil's approval in the app, email goes from several Gmail accounts under spam-aware
caps, follow-ups stay in the same thread from the same sender, LinkedIn is handed to Claude in Chrome.

## Goals / non-goals / anti-goals
- Goals: structured email drafts with the resume PDF; Outbox screen (edit, approve, send); sticky sender
  per contact; daily caps with warm-up ramp, per-company cap, send window; follow-ups at +4 and +7 days
  that stop on reply or bounce; LinkedIn queue limited to approved rows and caps (15/day, 80/7 days).
- Non-goals: reply polling (workstream G), OAuth consent flow (Dharmil does it once per account),
  cloud hosting, writing the tracker sheet.
- Anti-goals: a duplicate email; Claude approving or sending by itself; a draft with unfilled text
  going out.

## Approaches
1. Claude drafts and sends through a Gmail MCP. Rejected: non-deterministic, costs usage, hard to cap.
2. App drafts from templates, Dharmil approves in the app, deterministic code sends through the Gmail
   REST API. Chosen: cheap, testable, caps and checks live in code.
3. Gmail drafts that Dharmil sends by hand. Rejected: defeats the daily loop.
LinkedIn has no API we may use, so Claude in Chrome sends, but only what `outbox` MCP's queue returns,
and the MCP records the send (caps re-checked there).

## Decisions
- Approval and send are only reachable from the app. `outreach-db`'s `transition_message` now refuses
  `approved`/`sent`; `outbox` MCP can only read the LinkedIn queue and mark a LinkedIn row sent.
- Placeholders: settings hold `[[EDIT ME]]` markers; a draft containing one cannot be approved.
- Duplicate protection: `SendJournal` logs intent before Gmail is called. An unknown outcome (timeout)
  blocks that message until Dharmil checks the Sent folder and resolves it.
- Follow-up threading: same `threadId`, `In-Reply-To`/`References` from the thread's last message,
  `Re: <subject>`. Reply detection reads the thread before each follow-up.
- Settings are a JSON file (`data/outbox-settings.json`); tokens live in `secrets/gmail/<sender>.json`.

## Review findings addressed (Opus pass)
- A browser agent could open the local app and click Approve/Send: a PreToolUse hook now blocks Claude in
  Chrome from loopback and `file:` URLs. Residual risk: the hook sees URL arguments, not typed address-bar
  input; `/send` also has no shell and no page scripting. Keep the app tab out of the agent's tab group.
- Gmail 5xx on send is an unknown outcome (journal stays pending), not a retryable failure.
- Approve carries a content fingerprint; a change since the page loaded is refused.
- Custom attachments must sit in the resume folder, and the card shows what is attached.
- LinkedIn `mark_linkedin_sent` records a fact (approval check only); window and caps gate the queue.
- Resolving an unknown send as "sent" records it without re-running send checks and accepts a thread id.
