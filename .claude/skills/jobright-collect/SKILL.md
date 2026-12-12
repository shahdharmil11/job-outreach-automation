---
name: jobright-collect
description: Collect Jobright roles posted in the last 24 hours plus liked roles from the signed-in Chrome and save them with ingest_roles. Use for /collect-roles.
---

# Collect Jobright roles

Goal: get every role on Jobright's "Past 24 hours" list and every "Liked" role into the outreach
DB. You only READ the pages and pass what you saw to `ingest_roles`; the server cleans, filters,
dedupes and scores. Do not score, rank or judge roles yourself.

## Hard rules
- Never enter passwords, create accounts, solve CAPTCHAs or type verification codes. Use the
  already signed-in Chrome only. If Jobright shows a sign-in page, stop and report
  "Jobright is signed out"; do not try to log in.
- Stay on jobright.ai. Do not open LinkedIn or any other site. Do not click Apply, Like, Unlike,
  Hide or anything that changes the account. Reading and scrolling only.
- Never invent a company domain. If the company's own website is not on the page, leave it out and
  let the server report the item; list those companies in your final message.
- Use only the chrome-devtools tools and `ingest_roles` / `list_roles`. Cheap steps first: prefer
  `evaluate_script` over screenshots; take a screenshot only if the text snapshot is unusable.

## Steps
1. `list_pages`, then `select_page` on an existing jobright.ai tab, or `new_page` to
   https://jobright.ai/jobs/recommend. Wait for job cards to appear (`wait_for`).
2. **Recent list.** Set the date filter to "Past 24 hours" (the filter control near the top of the
   list). Confirm the list header or filter chip shows it before reading.
3. Read the list: use `evaluate_script` to return, for each visible job card, one object:
   `job_url` (link to /jobs/info/<id>), `title`, `company`, `location`, `posted` (the text as
   shown, e.g. "3 hours ago"), and `company_url` if a company website link is on the card.
   Scroll the list container and repeat until no new cards appear or you have 80 cards.
4. **Company website.** For cards without `company_url`, open the card's detail panel (click the
   card) and read the company website link there; the detail panel also shows `apply_url`
   (the external "Apply" link: read its href, do not click it). Skip a card's detail if it already has both.
5. **Liked list.** Open the "Liked" tab (sidebar or top navigation of Jobright) and read it the same
   way, adding `"liked": true` to every item from this tab. A role seen in both lists: send it
   once with `"liked": true`.
6. Call `ingest_roles` with the items, at most 40 per call. Re-send nothing that already succeeded.
   Items reported in `errors` that name a missing company domain: try the company's Jobright
   page once; if still missing, give up on that item.
7. Final message (keep it short): created / updated / unchanged / skipped counts from the tool,
   how many items were liked, and the list of companies that had no usable domain. Stop.

## If something looks wrong
- Zero cards after the filter: say so plainly with the page title; do not retry in a loop.
- Page layout differs from the above: adapt (read visible text), but never click anything that
  changes the account. Two failed attempts at the same step: stop and report what you saw.
