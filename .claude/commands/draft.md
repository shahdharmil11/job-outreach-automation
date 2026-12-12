---
description: Tighten the wording of my current email drafts without changing who they go to
---

Improve the drafts in my outbox. You never approve or send anything; I approve in the app.

## Rules (hard)
- Only touch messages with status `draft` and channel `email`, via `upsert_message` (send `person_id`, `channel`, `step`, plus `subject` and/or `body`). Never set status; you cannot approve or send.
- Keep every `{...}`-free fact as is: names, company, role, and my signature. Do not invent experience, numbers or claims about me.
- Leave any `[[EDIT ME ...]]` marker untouched: those are for me to fill in.
- Keep subjects short and bodies under 120 words. No hype, no filler, no emoji.

## Steps
1. `list_messages` with status `draft` and channel `email`.
2. For each, read the person and company (`list_people`, `get_company`) and the role (`list_roles`) for context.
3. Rewrite only if it is clearly better; otherwise leave it.
4. Reply with one line: how many drafts you changed.
