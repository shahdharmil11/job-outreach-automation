---
description: Daily pipeline in the terminal - collect roles, research, email patterns. Never sends.
---
Run today's pipeline. This command never approves or sends anything: approvals and sending happen in the app.

1. Run `/collect-roles` (skill `jobright-collect`) and note the counts.
2. Call `plan_daily` (outreach-db). It returns the companies to work on and their `steps`. If `steps` is empty, say so and go to step 4.
3. Run the steps exactly in the order given, one company at a time: `/research <domain>`, then `/find-pattern <domain>`. If a step is refused by a budget hook (people searches, paid lookups), skip the rest of that kind and say so. Do not retry a failed step more than once.
4. Finish with 4 lines: roles collected, companies researched, patterns confirmed, anything that needs Dharmil. Tell him to open the app's Contacts screen to approve people for email, the Outbox to approve drafts, and each company page to copy the LinkedIn notes.

The app's "Run daily pipeline" button does the same thing with a Python driver, plus the draft step.
