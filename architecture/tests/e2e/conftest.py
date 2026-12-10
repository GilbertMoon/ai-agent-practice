"""Browser E2E fixtures: real Chrome / Edge via Playwright, local static server, request + console monitors.

AX_CHANNELS=chrome,msedge (default)   AX_SHOT_DIR=<dir> to save screenshots.
"""
import functools
import http.server
import os
import threading

import pytest
from axpaths import ROOT
from playwright.sync_api import sync_playwright

CHANNELS = [c for c in os.environ.get("AX_CHANNELS", "chrome,msedge").split(",") if c]


@pytest.fixture(scope="session")
def server():
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass
    class Serve(http.server.ThreadingHTTPServer):
        # Two browsers open a page's dozen assets at once, across many contexts. The default accept
        # backlog of 5 overflows under that and the OS refuses the connection, which the page
        # reports as a console error on a resource that never arrived - the real cause of the
        # intermittent failures this suite used to show.
        request_queue_size = 256
        daemon_threads = True

    h = functools.partial(Quiet, directory=str(ROOT))
    srv = Serve(("127.0.0.1", 0), h)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


@pytest.fixture(scope="session")
def pw():
    with sync_playwright() as p:
        yield p


@pytest.fixture(scope="session", params=CHANNELS)
def browser(pw, request):
    b = pw.chromium.launch(channel=request.param)
    b.channel_name = request.param
    yield b
    b.close()


class Watched:
    def __init__(self, page, origin):
        self.page, self.origin = page, origin
        self.errors, self.requests = [], []
        self.retried = False
        page.on("console", lambda m: self.errors.append(f"console.{m.type}: {m.text}") if m.type in ("error", "warning") else None)
        page.on("pageerror", lambda e: self.errors.append(f"pageerror: {e}"))
        page.on("request", lambda r: self.requests.append(r.url))

    def external(self):
        ok = (self.origin or "\0", "data:", "file:", "about:", "blob:")
        return [u for u in self.requests if not u.startswith(ok)]

    def open(self, url):
        """Navigate and wait for the Explorer to report itself ready.

        Two browser channels open a few hundred contexts over a full run; on a loaded machine one
        cold start can miss even a generous deadline. Retrying the *navigation* once removes that
        environmental failure without relaxing anything a test asserts afterwards.
        """
        for attempt in (1, 2):
            try:
                self.page.goto(url, wait_until="domcontentloaded")
                self.page.wait_for_selector("html[data-ax-ready='1']", timeout=30000)
                return self.page
            except Exception:
                if attempt == 2:
                    raise
                # keep what the first attempt logged: an init-time console error is exactly what
                # would also stop `data-ax-ready` from appearing, and dropping it would hide the
                # cause of the retry. `requests` is kept for the same reason.
                self.retried = True
                self.page.goto("about:blank")
        return self.page


@pytest.fixture
def make_page(browser, server):
    ctxs = []

    def mk(w=1920, h=1080, origin=True):
        ctx = browser.new_context(viewport={"width": w, "height": h})
        ctxs.append(ctx)
        return Watched(ctx.new_page(), server if origin else None)
    yield mk
    for c in ctxs:
        c.close()
