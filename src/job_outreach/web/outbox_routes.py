"""Outbox and Settings screens (workstream F). Approval and sending are human clicks here."""

from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import BackgroundTasks, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from job_outreach.models import (
    Channel,
    Company,
    EmailAddress,
    Message,
    MessageStatus,
    Person,
    ValidationError,
)
from job_outreach.outbox.compose import find_placeholders
from job_outreach.outbox.priority import draft_priority
from job_outreach.outbox.service import OutboxService
from job_outreach.outbox.settings import from_json, load_settings, to_json
from job_outreach.store import IllegalTransition

_ORDER = {s: i for i, s in enumerate(MessageStatus)}


def register(
    app: FastAPI,
    box: OutboxService | None,
    settings_path: Path,
    token_dir: Path,
    page: Callable[..., Any],
) -> None:
    if box is None:
        for path, label in (("/outbox", "Outbox"), ("/settings", "Settings")):

            def unavailable(request: Request, path=path, label=label):
                return page(request, "placeholder.html", path, label=label, ws="F (outbox off)")

            app.get(path, response_class=HTMLResponse)(unavailable)
        return
    repo = box._repo
    last_batch: dict[str, Any] = {"text": ""}
    batch_running = threading.Event()

    def back(notice: str = "", error: str = "") -> RedirectResponse:
        q = "&".join(f"{k}={quote(v)}" for k, v in (("notice", notice), ("error", error)) if v)
        return RedirectResponse("/outbox" + (f"?{q}" if q else ""), status_code=303)

    def act(fn: Callable[[], Any], ok: str) -> RedirectResponse:
        try:
            fn()
        except (ValidationError, IllegalTransition, RuntimeError) as exc:
            return back(error=str(exc))
        return back(notice=ok)

    @app.get("/outbox", response_class=HTMLResponse)
    def outbox(
        request: Request,
        status: str = "",
        channel: str = "",
        notice: str = "",
        error: str = "",
    ):
        try:
            filters = {
                "status": MessageStatus(status) if status else None,
                "channel": Channel(channel) if channel else None,
            }
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        rows = []
        for m in repo.list(Message, **filters):
            person = repo.get(Person, m.person_id)
            address = repo.get(EmailAddress, m.person_id)
            company = repo.get(Company, person.company_domain) if person else None
            score, reasons = draft_priority(m, person, company, address)
            rows.append(
                {
                    "m": m,
                    "person": person,
                    "company": company,
                    "address": address.address if address else None,
                    "version": box.version(m),
                    "todo": find_placeholders(m.body) + find_placeholders(m.subject or ""),
                    "score": score,
                    "reasons": reasons,
                }
            )
        # Best first inside each status: score high to low, then a stable tie-break.
        rows.sort(key=lambda r: (_ORDER[r["m"].status], -r["score"], r["m"].person_id, r["m"].step))
        counts = {s: len(repo.list(Message, status=s)) for s in MessageStatus}
        return page(
            request,
            "outbox.html",
            "/outbox",
            rows=rows,
            counts=counts,
            snap=box.snapshot(),
            statuses=list(MessageStatus),
            channels=list(Channel),
            f_status=status,
            f_channel=channel,
            notice=notice,
            error=error,
            last_batch=last_batch["text"],
            LINKEDIN=(Channel.LINKEDIN_INVITE, Channel.LINKEDIN_DM),
        )

    @app.post("/outbox/drafts")
    def drafts(domain: str = Form("")):
        def run():
            made = box.create_drafts(domain.strip() or None)
            follow = box.create_followups()
            skipped = len(made.skipped)
            raise_notice[0] = (
                f"Created {len(made.created)} drafts and {len(follow.created)} follow-ups"
                + (f"; {skipped} skipped (no email address)" if skipped else "")
            )

        raise_notice = [""]
        try:
            run()
        except (ValidationError, IllegalTransition) as exc:
            return back(error=str(exc))
        return back(notice=raise_notice[0])

    @app.post("/outbox/edit")
    def edit(key: str = Form(...), subject: str = Form(""), body: str = Form(...)):
        return act(lambda: box.edit(key, subject=subject or None, body=body), "Saved")

    @app.post("/outbox/approve")
    def approve(key: str = Form(...), version: str = Form("")):
        return act(lambda: box.approve(key, version=version or None), "Approved")

    @app.post("/outbox/linkedin")
    def linkedin(key: str = Form(...), body: str = Form(...), do: str = Form(...)):
        """The company page's note buttons: save the wording, or record that he sent it himself."""
        person = repo.get(Person, key.split(":")[0])
        if person is None or do not in ("save", "sent"):
            raise HTTPException(404, "no such note")
        # a textarea posts CRLF line ends; store what he sees
        body = body.replace("\r\n", "\n")
        try:
            if do == "save":
                box.edit(key, body=body)
            else:
                box.sent_by_hand(key, body)
            q = "notice=" + quote("Saved" if do == "save" else f"{person.full_name}: sent")
        except (ValidationError, IllegalTransition) as exc:
            q = "error=" + quote(str(exc))
        return RedirectResponse(f"/companies/{person.company_domain}?{q}", status_code=303)

    @app.post("/outbox/unapprove")
    def unapprove(key: str = Form(...)):
        return act(lambda: box.unapprove(key), "Moved back to draft")

    @app.post("/outbox/stop")
    def stop(key: str = Form(...)):
        return act(lambda: box.stop(key), "Stopped")

    @app.post("/outbox/replied")
    def replied(key: str = Form(...)):
        return act(lambda: box.mark_replied(key), "Marked replied")

    @app.post("/outbox/bounced")
    def bounced(key: str = Form(...)):
        return act(lambda: box.mark_bounced(key), "Marked bounced")

    @app.post("/outbox/send")
    def send_one(key: str = Form(...)):
        return act(lambda: box.send_email(key), "Sent")

    def run_batch() -> None:
        try:
            r = box.send_batch()
            last_batch["text"] = (
                f"Last batch: {len(r.sent)} sent, {len(r.deferred)} waiting, {len(r.failed)} failed"
                + "".join(f"\n{k}: {why}" for k, why in (*r.deferred, *r.failed))
            )
        except ValidationError as exc:
            last_batch["text"] = f"Last batch refused: {exc}"
        finally:
            batch_running.clear()

    @app.post("/outbox/send-all")
    def send_all(tasks: BackgroundTasks):
        if batch_running.is_set():
            return back(error="a batch is already running")
        batch_running.set()
        tasks.add_task(run_batch)  # sender gaps make this slow; the page shows the result later
        return back(notice="Sending approved emails; reload to see progress")

    @app.post("/outbox/resolve")
    def resolve(key: str = Form(...), was_sent: str = Form(...)):
        return act(lambda: box.resolve_unfinished(key, was_sent=was_sent == "yes"), "Recorded")

    # --- settings ----------------------------------------------------------------------------

    def settings_page(request: Request, text: str, error: str = "", status_code: int = 200):
        try:
            current = from_json(text)
        except ValidationError:
            current = load_settings(settings_path)
        checks = [
            ("Resume PDF", Path(current.resume_path).is_file(), current.resume_path),
            ("Sender accounts", bool(current.senders), f"{len(current.senders)} configured"),
            (
                "Templates written",
                not any(
                    find_placeholders(t)
                    for t in (
                        current.signature,
                        current.email_subject,
                        current.email_body,
                        current.followup_body,
                        current.linkedin_note,
                    )
                ),
                "replace every [[EDIT ME]] marker",
            ),
        ] + [
            (
                f"Gmail token for {s.id}",
                (token_dir / f"{s.id}.json").is_file(),
                str(token_dir / f"{s.id}.json"),
            )
            for s in current.senders
        ]
        resp = page(request, "settings.html", "/settings", text=text, error=error, checks=checks)
        resp.status_code = status_code
        return resp

    @app.get("/settings", response_class=HTMLResponse)
    def settings(request: Request):
        return settings_page(request, to_json(load_settings(settings_path)))

    @app.post("/settings", response_class=HTMLResponse)
    def save_settings_form(request: Request, settings_json: str = Form(...)):
        try:
            new = from_json(settings_json)
        except ValidationError as exc:
            return settings_page(request, settings_json, error=str(exc), status_code=400)
        from job_outreach.outbox.settings import save_settings

        save_settings(settings_path, new)
        return RedirectResponse("/settings", status_code=303)
