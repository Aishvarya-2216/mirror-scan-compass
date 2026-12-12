"""Real loopback servers on OS-assigned ports. No internet access is needed."""

from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import httpx
import pytest

from app.main import create_app

FIXTURE = Path(__file__).resolve().parents[1] / "fixture"
REGRESSION = FIXTURE / "regression"


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
def clear_settings(monkeypatch):
    monkeypatch.delenv("MIRROR_ALLOWED_ORIGINS", raising=False)
    monkeypatch.delenv("MIRROR_FIXTURE_PORT", raising=False)


def local_api():
    transport = httpx.ASGITransport(app=create_app())
    return httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1")


@pytest.fixture
async def client():
    async with local_api() as api:
        yield api


@pytest.fixture
async def fixture_client(sites):
    # Read the fixture port only after the servers have started.
    async with local_api() as api:
        yield api


@dataclass
class Site:
    origin: str
    hits: list[str] = field(default_factory=list)


@contextmanager
def serve(other_origin=""):
    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(FIXTURE), **kwargs)

        def log_message(self, *args):
            pass

        def do_POST(self):
            site.hits.append(self.path)
            self.send_error(405)

        def do_GET(self):
            site.hits.append(self.path)
            if self.path == "/boundaries":
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(
                    f"""
                    <title>Boundaries</title>
                    <a href="{other_origin}/external">Another port</a>
                    <a href="file:///ignored">File</a>
                    <a href="/redirect">Redirect</a>
                    <a href="/disconnect">Connection closed</a>
                    <a href="/unavailable">Server error</a>
                    <a href="/requests">Subrequests</a>
                    <a href="/isolated">Next page</a>
                    <script>localStorage.setItem("previous", "true");</script>
                    """.encode()
                )
            elif self.path == "/isolated":
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(
                    b'<script>document.title = localStorage.getItem("previous") || "Fresh";</script>'
                )
            elif self.path == "/unavailable":
                self.send_error(503)
            elif self.path == "/redirect":
                self.send_response(302)
                self.send_header("Location", other_origin + "/destination")
                self.end_headers()
            elif self.path == "/disconnect":
                self.close_connection = True
            elif self.path == "/empty":
                self.send_response(204)
                self.end_headers()
            elif self.path == "/busy":
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(b"<script>throw new Error('fixture')</script>" * 60)
                for i in range(105):
                    self.wfile.write(f'<a href="/page/{i}">link</a>'.encode())
                for i in range(60):
                    self.wfile.write(f'<img src="/missing/{i}">'.encode())
            elif self.path == "/requests":
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(
                    f"""
                    <title>Request policy</title>
                    <img src="{other_origin}/image">
                    <img src="/redirect">
                    <img src="/disconnect">
                    <iframe src="{other_origin}/frame"></iframe>
                    <script>
                      fetch('/write', {{method: 'POST'}}).catch(() => {{}});
                      fetch('{other_origin}/fetch').catch(() => {{}});
                      new WebSocket('{other_origin.replace("http:", "ws:")}/socket');
                    </script>
                """.encode()
                )
            else:
                super().do_GET()

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        site = Site(f"http://127.0.0.1:{server.server_port}")
        thread = Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        try:
            yield site
        finally:
            server.shutdown()
            thread.join()


@pytest.fixture
def sites(monkeypatch):
    with serve() as forbidden, serve(forbidden.origin) as approved:
        monkeypatch.setenv("MIRROR_FIXTURE_PORT", approved.origin.rsplit(":", 1)[1])
        yield approved, forbidden


# --------------------------------------------------------------------------- #
# Phase 5 regression fixtures
# --------------------------------------------------------------------------- #


@dataclass
class RegressionSite:
    """One loopback server whose document root can be swapped between runs.

    The buggy and corrected fixture trees live in separate directories but are
    served from the *same* origin, so a regression test generated against the
    buggy build can be replayed unchanged against the corrected build: only the
    files behind each URL change, never the URL itself.
    """

    root: Path
    origin: str = ""


@contextmanager
def serve_tree(site: RegressionSite):
    """Serve ``site.root``. ``site.root`` is read on every request, so a test can
    switch trees by assigning to it."""

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(site.root), **kwargs)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        site.origin = f"http://127.0.0.1:{server.server_port}"
        thread = Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        try:
            yield site
        finally:
            server.shutdown()
            thread.join()


@pytest.fixture
def regression_site(monkeypatch):
    """Start on the buggy tree and register the port as the approved fixture."""
    site = RegressionSite(root=REGRESSION / "buggy")
    with serve_tree(site):
        monkeypatch.setenv("MIRROR_FIXTURE_PORT", site.origin.rsplit(":", 1)[1])
        yield site
