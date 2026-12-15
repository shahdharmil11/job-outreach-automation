---
name: jobright-collect
description: Collect Jobright roles posted in the last 24 hours plus liked roles from the app's signed-in Chrome and save them. Use for /collect-roles.
---

# Collect Jobright roles

Call `collect_roles` (outreach-db) once. It opens Jobright in the app's own Chrome window, reads the
Recommended and Liked lists and saves, dedupes and scores the roles in plain Python. His filters on
Jobright decide what is in the list.

- Do not open Jobright, or any other site, yourself.
- "signed out": stop and tell Dharmil to sign in to Jobright in the app's Chrome window. Never enter
  passwords, create accounts, solve CAPTCHAs or type verification codes.
- No roles: say so plainly. Do not retry in a loop.

Final message: read / created / updated / skipped counts and the companies listed in `errors`.
