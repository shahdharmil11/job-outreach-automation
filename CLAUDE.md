# CLAUDE.md

Job-outreach pipeline (see README). Owner: Dharmil.

## Workflow
- Use the Superpowers skills: brainstorm -> write a plan -> TDD -> verify before claiming done. Do not add other skill libraries.

## Branching
- Treat `main` as protected by convention (no GitHub rule yet): no direct pushes, no force-push. It only changes through a PR with CI green (ruff + pytest), merged by **squash**.
- Short-lived branches off the latest `main`, one task each: `feat/<topic>`, `fix/<topic>`, `chore/<topic>`. Delete after merge.
- Conventional commits: `feat: ...`, `fix: ...`, `chore: ...`, `docs: ...`, `test: ...`, `refactor: ...`.
- The PR title follows the same format (it becomes the squash commit). Keep PRs small and focused.
- Commit small. Run tests and lint before every commit.
- Local-first for now; no cloud infrastructure until a later decision.

## Python (uv + pytest)
- Python >=3.11, deps via `uv add` / `uv sync`; lockfile `uv.lock` is committed.
- Source in `src/job_outreach/`, tests in `tests/`. Write the failing test first.
- Run: `uv run pytest`, `uv run ruff check .`, `uv run ruff format .`.
- Prefer small deterministic functions with typed inputs/outputs; keep I/O (APIs, sheets, Gmail) at the edges so core logic is unit-testable.

## TypeScript / Node (only if a task needs it)
- Node LTS, strict TypeScript (`"strict": true`), tests with vitest, lint with eslint.
- Keep it in its own folder with its own `package.json`; commit the lockfile.

## Secrets (hard rule)
- Never commit secrets, API keys, tokens, cookies, resumes with personal data, or contact lists. Use `.env` (git-ignored); document names only in `.env.example`.
- Never read `.env` or credential files. Never enter passwords, create accounts, solve CAPTCHAs, or type emailed verification codes; use already signed-in sessions only.

## Budget and cost
- Roughly $75/day of usage. Prefer cheap deterministic steps; avoid reruns and broad scans.
- Models: Sonnet 5.5 for routine implementation, Opus 5.5 for design/research/review. Never Haiku.
- Paid lookups (Apollo, RocketReach, Hunter) come last: research on LinkedIn/web first; spend credits only to confirm a company's email pattern.

## Tracker
Google Sheet "LinkedIn Outreach Tracker", id `1gOQd3419SH58E8S2Kzem02g9lgwVL1V_CLgQ7T9A7NM`. Never write empty strings over existing cells.
