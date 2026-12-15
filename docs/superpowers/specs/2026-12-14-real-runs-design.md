# Real runs: own Chrome, no LinkedIn, a note per person

## Problem
Real runs returned nothing. The app was running with `--fake`; a real run had no usable Chrome, loaded
about 480 tools from personal plugins ($0.27 for an empty run), and the budget hooks did not match the
account connectors' names (`mcp__claude_ai_*`).

## Decisions
- The app starts its own Chrome profile on a loopback port. Roles are read in Python, not by Claude.
- The app never opens LinkedIn: automation can get the account restricted. People come from RocketReach
  people search, the people Jobright links to a role, and web search. Notes are sent by hand.
- Runs load project settings and only the MCP servers the command names.
- Research writes a ranked list and one note per person for one exact role, using facts from
  `data/profile.md` only. A stored note is never replaced.
- A company pattern is confirmed by two agreeing addresses, or one that agrees with the published format.
  An address the provider verified may be used even if the pattern is unconfirmed.

## Limits
RocketReach free: 50 people searches a month (2 per company) and 5 lookups. Hunter is the way to more
email patterns. Apollo's free plan allows neither people search nor enrichment.
