"""FastAPI + HTMX-style server-rendered shell. Screens are queues/logs; buttons enqueue runs."""

from __future__ import annotations

import html
import json
import time
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, StreamingResponse
from fastapi.templating import Jinja2Templates

from job_outreach.models import Role, RoleStatus
from job_outreach.outbox.service import OutboxService
from job_outreach.runs.commands import REGISTRY, build_prompt, get_command
from job_outreach.runs.store import RunStore
from job_outreach.store import Repo
from job_outreach.web import outbox_routes, research_routes
from job_outreach.web.today import today_summary

TEMPLATES = Jinja2Templates(directory=Path(__file__).parent / "templates")
ALLOWED_HOSTS = frozenset({"localhost", "127.0.0.1", "[::1]"})
DAILY_BUDGET_USD = 75.0

ROLE_VIEWS = ("new", "kept", "skipped", "all")
SETTABLE_ROLE_STATUSES = (RoleStatus.NEW.value, RoleStatus.KEPT.value, RoleStatus.SKIPPED.value)

# (path, label, workstream that will fill it in)
SCREENS = [
    ("/", "Today", "G"),
    ("/roles", "Roles", "D"),
    ("/companies", "Companies", None),
    ("/contacts", "Contacts", None),
    ("/outbox", "Outbox", None),
    ("/runs", "Runs", None),
    ("/settings", "Settings", None),
]


def _host_only(host_header: str) -> str:
    if host_header.startswith("["):
        return host_header.split("]")[0] + "]"
    return host_header.split(":")[0]


def create_app(
    store: RunStore,
    *,
    repo: Repo | None = None,
    outbox: OutboxService | None = None,
    settings_path: Path = Path("data/outbox-settings.json"),
    token_dir: Path = Path("secrets/gmail"),
    sse_poll: float = 0.3,
    daily_budget: float = DAILY_BUDGET_USD,
    demo: bool = False,
    allowed_hosts: set[str] | frozenset[str] = ALLOWED_HOSTS,
) -> FastAPI:
    app = FastAPI(title="Job outreach", docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        # Runs can drive the user's signed-in Chrome, so refuse DNS-rebinding and cross-site posts.
        host = request.headers.get("host", "")
        if _host_only(host) not in allowed_hosts:
            return PlainTextResponse("bad host", status_code=400)
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("origin")
            if origin and urlsplit(origin).netloc != host:
                return PlainTextResponse("cross-origin request refused", status_code=403)
            if request.headers.get("sec-fetch-site") == "cross-site":
                return PlainTextResponse("cross-site request refused", status_code=403)
        return await call_next(request)

    def page(request: Request, template: str, active: str, **ctx):
        return TEMPLATES.TemplateResponse(
            request, template, {"screens": SCREENS, "active": active, "demo": demo, **ctx}
        )

    research_routes.register(app, repo, page)
    outbox_routes.register(app, outbox, settings_path, token_dir, page)

    @app.get("/healthz")
    def healthz() -> dict:
        return {"ok": True}

    @app.get("/", response_class=HTMLResponse)
    def today(request: Request):
        return page(
            request,
            "today.html",
            "/",
            commands=REGISTRY,
            recent=store.list_runs(8),
            spent=store.cost_today(),
            budget=daily_budget,
            summary=today_summary(repo, outbox, store),
        )

    for path, label, workstream in SCREENS:
        if workstream and path not in ("/", "/roles"):

            def make(path=path, label=label, workstream=workstream):
                def screen(request: Request):
                    return page(request, "placeholder.html", path, label=label, ws=workstream)

                return screen

            app.get(path, response_class=HTMLResponse)(make())

    @app.get("/roles", response_class=HTMLResponse)
    def roles(request: Request, status: str = "new", liked: int = 0):
        view = status if status in ROLE_VIEWS else "new"
        rows = []
        if repo is not None:
            rows = repo.list(Role, status=view if view != "all" else None)
            if liked:
                rows = [r for r in rows if r.liked]
            rows.sort(key=lambda r: (r.score or 0.0, r.posted_at or ""), reverse=True)
        return page(
            request,
            "roles.html",
            "/roles",
            roles=rows,
            view=view,
            views=ROLE_VIEWS,
            liked_only=bool(liked),
            has_repo=repo is not None,
            collect=REGISTRY["collect-roles"],
        )

    @app.post("/roles/status")
    def set_role_status(key: str = Form(...), status: str = Form(...), view: str = Form("")):
        if repo is None:
            raise HTTPException(503, "no database attached")
        if status not in SETTABLE_ROLE_STATUSES:
            raise HTTPException(400, f"status must be one of {', '.join(SETTABLE_ROLE_STATUSES)}")
        role = repo.get(Role, key)
        if role is None:
            raise HTTPException(404, "no such role")
        repo.upsert(
            Role, {"source": role.source, "source_job_id": role.source_job_id, "status": status}
        )
        target = f"/roles?status={view}" if view in ROLE_VIEWS and view != "new" else "/roles"
        return RedirectResponse(target, status_code=303)

    @app.get("/runs", response_class=HTMLResponse)
    def runs(request: Request):
        listing = store.list_runs(100)
        return page(
            request,
            "runs.html",
            "/runs",
            runs=listing,
            active_run=any(not r.status.terminal for r in listing),
        )

    @app.post("/runs")
    def start_run(command: str = Form(...), arg: str = Form("")):
        try:
            spec = get_command(command)
            build_prompt(command, arg)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        run = store.create_run_if_inactive(command, arg.strip() or None, model=spec.model)
        return RedirectResponse(f"/runs/{run.id}", status_code=303)

    @app.get("/runs/{run_id}", response_class=HTMLResponse)
    def run_detail(request: Request, run_id: int):
        run = store.get_run(run_id)
        if run is None:
            raise HTTPException(404, "no such run")
        return page(request, "run_detail.html", "/runs", run=run)

    @app.post("/runs/{run_id}/stop")
    def stop_run(run_id: int):
        if store.get_run(run_id) is None:
            raise HTTPException(404, "no such run")
        store.request_stop(run_id)
        return RedirectResponse(f"/runs/{run_id}", status_code=303)

    @app.get("/runs/{run_id}/events")
    def run_events(request: Request, run_id: int, after: int = 0):
        if store.get_run(run_id) is None:
            raise HTTPException(404, "no such run")
        last = request.headers.get("last-event-id")
        cursor = int(last) if last and last.isdigit() else after

        def stream() -> Iterator[str]:
            nonlocal cursor
            while True:
                run = store.get_run(run_id)  # read status first so late events aren't missed
                events = store.events_after(run_id, cursor)
                for ev in events:
                    cursor = ev.id
                    payload = {
                        "kind": ev.kind,
                        "summary": ev.summary,
                        "at": ev.at,
                        "html": html.escape(ev.summary),
                    }
                    yield f"id: {ev.id}\nevent: run-event\ndata: {json.dumps(payload)}\n\n"
                if run is None or (run.status.terminal and not events):
                    final = {
                        "status": run.status.value if run else "gone",
                        "cost_usd": run.cost_usd if run else None,
                        "turns": run.turns if run else None,
                        "error": run.error if run else None,
                    }
                    yield f"event: done\ndata: {json.dumps(final)}\n\n"
                    return
                if not events:
                    yield ": keep-alive\n\n"
                    time.sleep(sse_poll)

        return StreamingResponse(
            stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"}
        )

    return app
