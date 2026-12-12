---
description: Send the approved LinkedIn invites and DMs from my signed-in Chrome (approved rows only)
---

Send my approved LinkedIn messages using Claude in Chrome. Be deterministic and cheap. Email is not your job: the app sends email itself.

## Rules (hard)
- Only items returned by `linkedin_queue` may be sent, exactly as written (`text`), to exactly that `linkedin_url`. Never edit the text, never send anything else, never message anyone not in the queue.
- Never log in, solve a CAPTCHA, enter a code or accept a security prompt. If LinkedIn shows a login wall, CAPTCHA or "unusual activity" page, stop immediately and report it.
- Call `mark_linkedin_sent` for a key only after you saw LinkedIn confirm that invite or message was sent. If `mark_linkedin_sent` refuses (cap, window), stop and report it.
- If an item cannot be sent (already connected, profile gone, no Connect button), skip it, leave it unmarked and report why.
- One tab. Pace yourself: wait a few seconds between profiles.

## Steps
1. Call `linkedin_queue`. If `items` is empty, report that nothing is approved or the window/caps are used up, and stop.
2. For each item in order: open its `linkedin_url`.
   - `kind` is `invite`: use Connect, choose "Add a note", paste `text`, send.
   - `kind` is `dm`: open Message, paste `text`, send.
3. After each confirmed send, call `mark_linkedin_sent` with its `key`.
4. Reply with 3 lines: sent count, skipped (with reasons), anything blocked.
