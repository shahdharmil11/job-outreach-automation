"""A very small synchronous Chrome DevTools client: open a tab, go to a URL, run a read script."""

from __future__ import annotations

import itertools
import json
import time
import urllib.request
from collections.abc import Callable
from types import TracebackType
from typing import Any
from urllib.parse import quote

from websockets.sync.client import connect

from job_outreach.browser.launch import PORT, ChromeUnavailable


class PageError(RuntimeError):
    """The page did not load, or a script on it failed."""


class Tab:
    """One browser tab. Use as a context manager so the tab is always closed."""

    def __init__(self, port: int = PORT, timeout: float = 30.0) -> None:
        self._port, self._timeout = port, timeout
        self._ids = itertools.count(1)
        self._events: list[dict[str, Any]] = []
        try:
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/json/new?{quote('about:blank')}", method="PUT"
            )
            with urllib.request.urlopen(req, timeout=5) as r:
                self._target = json.load(r)
        except OSError as exc:
            raise ChromeUnavailable(
                "the app's Chrome window is not running; restart the app to open it"
            ) from exc
        self._ws = connect(self._target["webSocketDebuggerUrl"], max_size=None, open_timeout=10)
        self.call("Page.enable")
        # render and lazy-load as if focused, even behind other windows
        self.call("Emulation.setFocusEmulationEnabled", {"enabled": True})

    def __enter__(self) -> Tab:
        return self

    def __exit__(
        self, kind: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        try:
            self.call("Page.close")
        except Exception:
            pass
        self._ws.close()

    def call(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        msg_id = next(self._ids)
        self._ws.send(json.dumps({"id": msg_id, "method": method, "params": params or {}}))
        deadline = time.monotonic() + self._timeout
        while (left := deadline - time.monotonic()) > 0:
            try:
                msg = json.loads(self._ws.recv(timeout=left))
            except TimeoutError:
                break
            if msg.get("id") != msg_id:
                if "method" in msg:
                    self._events.append(msg)
                continue  # an event, or a late reply
            if "error" in msg:
                raise PageError(f"{method}: {msg['error'].get('message')}")
            return msg.get("result") or {}
        raise PageError(f"{method}: no answer within {self._timeout:.0f}s")

    def goto(self, url: str) -> None:
        result = self.call("Page.navigate", {"url": url})
        if result.get("errorText"):
            raise PageError(f"could not open {url}: {result['errorText']}")

    def eval(self, expression: str) -> Any:
        out = self.call(
            "Runtime.evaluate",
            {"expression": expression, "returnByValue": True, "awaitPromise": True},
        )
        if "exceptionDetails" in out:
            detail = out["exceptionDetails"]
            text = (detail.get("exception") or {}).get("description") or detail.get("text")
            raise PageError(f"page script failed: {str(text)[:300]}")
        return (out.get("result") or {}).get("value")

    def wait_for(
        self, expression: str, timeout: float = 15.0, sleep: Callable[[float], None] = time.sleep
    ) -> bool:
        """Poll until the expression is truthy. Navigation can reset the page, so errors retry."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                if self.eval(expression):
                    return True
            except PageError:
                pass
            sleep(0.4)
        return False

    def _pump(self, seconds: float) -> None:
        """Collect events for a while."""
        deadline = time.monotonic() + seconds
        while (left := deadline - time.monotonic()) > 0:
            try:
                msg = json.loads(self._ws.recv(timeout=left))
            except TimeoutError:
                return
            if "method" in msg:
                self._events.append(msg)

    def capture(self, url: str, match: str, scrolls: int = 0, settle: float = 2.5) -> list[str]:
        """Open `url`, scroll, and return the bodies of JSON the page loaded whose URL has `match`.

        Listens only: the page decides what to request, as it would for a person scrolling."""
        self.call("Network.enable", {"maxTotalBufferSize": 100_000_000})
        self._events.clear()
        self.goto(url)
        self._pump(settle * 4)
        for _ in range(scrolls):
            self.wheel(2500)
            self._pump(settle)
        wanted, finished = {}, set()
        for e in self._events:
            p = e.get("params") or {}
            if e["method"] == "Network.responseReceived":
                r = p["response"]
                if match in r["url"] and "json" in (r.get("mimeType") or ""):
                    wanted[p["requestId"]] = r["url"]
            elif e["method"] == "Network.loadingFinished":
                finished.add(p["requestId"])
        bodies = []
        for rid in wanted:
            if rid in finished:
                try:
                    bodies.append(self.call("Network.getResponseBody", {"requestId": rid})["body"])
                except PageError:
                    pass  # evicted from the buffer
        self._events.clear()
        return bodies

    def wheel(self, dy: int = 900, x: int = 600, y: int = 500) -> None:
        self.call(
            "Input.dispatchMouseEvent",
            {"type": "mouseWheel", "x": x, "y": y, "deltaX": 0, "deltaY": dy},
        )
