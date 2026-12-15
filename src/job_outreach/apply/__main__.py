"""CLI: job-outreach-apply roles.json --resume R.pdf [--submit] [--overrides o.json].

roles.json: [{"company", "title", "url", "location"}]. Writes one JSON line per role to
data/applications.jsonl and a screenshot per filled form to data/apply-shots/.
"""

from __future__ import annotations

import argparse
import json
import os
from datetime import UTC, datetime
from pathlib import Path

from job_outreach.apply.answers import Profile
from job_outreach.apply.plan import Role, plan_roles


def _load_done(journal: Path) -> set[str]:
    if not journal.exists():
        return set()
    done = set()
    for line in journal.read_text().splitlines():
        row = json.loads(line)
        if row.get("status") in {"submitted"}:
            done.add(row["url"])
    return done


def main(argv: list[str] | None = None) -> int:
    from playwright.sync_api import sync_playwright

    ap = argparse.ArgumentParser(prog="job-outreach-apply")
    ap.add_argument("roles")
    ap.add_argument("--resume", required=True)
    ap.add_argument("--profile", default="data/profile.json")
    ap.add_argument("--overrides", default="data/answer-overrides.json")
    ap.add_argument("--already", default="", help="file of URLs already applied (one per line)")
    ap.add_argument("--journal", default="data/applications.jsonl")
    ap.add_argument("--submit", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args(argv)

    prof = json.loads(Path(a.profile).read_text())
    profile = Profile(**prof)
    over_path = Path(a.overrides)
    overrides = json.loads(over_path.read_text()) if over_path.exists() else {}
    overrides = {k.lower().rstrip("* ").strip(): v for k, v in overrides.items()}
    journal = Path(a.journal)
    journal.parent.mkdir(parents=True, exist_ok=True)
    shots = journal.parent / "apply-shots"
    shots.mkdir(exist_ok=True)
    already = _load_done(journal)
    if a.already and Path(a.already).exists():
        already |= {u.strip() for u in Path(a.already).read_text().splitlines() if u.strip()}

    roles = [Role(**r) for r in json.loads(Path(a.roles).read_text())]
    plans = plan_roles(roles, already)
    todo = [p for p in plans if p.action == "apply" and p.ats in {"ashby", "greenhouse", "lever"}]
    if a.limit:
        todo = todo[: a.limit]

    def log(p, status, notes="", missing=(), shot=""):
        row = {
            "at": datetime.now(UTC).isoformat(timespec="seconds"),
            "company": p.role.company, "title": p.role.title, "url": p.role.url,
            "location": p.role.location, "ats": p.ats, "status": status,
            "notes": notes, "missing": list(missing), "screenshot": shot,
        }  # fmt: skip
        with journal.open("a") as fh:
            fh.write(json.dumps(row) + "\n")
        print(f"{status:10} {p.role.company} | {p.role.title} | {notes}")

    for p in plans:
        if p.action != "apply":
            log(p, p.action, p.reason)
        elif p.ats not in {"ashby", "greenhouse", "lever"}:
            log(p, "needs_you", f"no filler for {p.ats} yet")

    exe = os.environ.get("APPLY_CHROMIUM") or None
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=exe, headless=True)
        for n, p in enumerate(todo):
            page = browser.new_page()
            from job_outreach.apply.fill import apply_once

            shot = shots / f"{n:03d}-{p.role.company[:20].replace('/', '_')}.png"
            try:
                out = apply_once(
                    page, p.role.url, p.ats, profile, Path(a.resume),
                    submit=a.submit, overrides=overrides, shot_path=shot,
                )  # fmt: skip
                log(p, out.status, out.notes, out.missing, out.screenshot)
            except Exception as e:  # noqa: BLE001 - one bad form must not stop the batch
                log(p, "error", f"{type(e).__name__}: {str(e)[:200]}")
            finally:
                page.close()
        browser.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
