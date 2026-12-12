"""Reviewed MIRROR fixtures served from a loopback origin the backend owns.

The Phase 5 tests serve these trees from an ephemeral loopback port they start
themselves. Phase 6 needs the same thing at runtime, so this module starts one
long-lived ``ThreadingHTTPServer`` bound to ``127.0.0.1`` on an OS-assigned port
and lets a caller swap the *document root* between the two reviewed trees
(``buggy`` and ``corrected``) behind the same origin.

Two properties matter:

* the document roots are hard-coded and reviewed — no caller-supplied path or
  host can be turned into a document root, so the demo can never be pointed at
  an arbitrary website;
* the server is only ever reached over loopback, so it is unreachable from
  outside the machine that runs the backend.
"""

from __future__ import annotations

from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock, Thread

#: ``backend/fixture/regression`` — the reviewed buggy/corrected trees.
FIXTURE_ROOT = Path(__file__).resolve().parents[2] / "fixture" / "regression"

#: The only two document roots the demo may serve.
FIXTURE_NAMES = ("buggy", "corrected")


class DemoFixtureSite:
    """One loopback server whose document root can be swapped between trees.

    ``root`` is read when a request handler is constructed, so assigning to it
    changes what every *subsequent* request serves without restarting the server.
    That is exactly what lets a regression test generated against the buggy build
    be replayed unchanged against the corrected build.
    """

    def __init__(self) -> None:
        self.root: Path = FIXTURE_ROOT / "buggy"
        self.origin: str = ""

    def use(self, name: str) -> None:
        if name not in FIXTURE_NAMES:
            raise ValueError(f"Unknown demonstration fixture: {name!r}")
        self.root = FIXTURE_ROOT / name


class _FixtureHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, directory=str(_site.root), **kwargs)

    def translate_path(self, path: str) -> str:
        # Serve exactly the four reviewed assets, never the fixture parent.
        if path in {
            "/personas/",
            "/personas/preview.json",
            "/personas/help.html",
            "/personas/explore.html",
        }:
            return str(
                FIXTURE_ROOT.parent
                / (path.lstrip("/") if path != "/personas/" else "personas/index.html")
            )
        return super().translate_path(path)

    def send_head(self):
        if self.headers.get("Host") != _site.origin.removeprefix("http://"):
            self.send_error(403)
            return None
        return super().send_head()

    def list_directory(self, path):
        self.send_error(403)
        return None

    def log_message(self, *args) -> None:  # pragma: no cover - silences scrollback
        pass


_site = DemoFixtureSite()
_lock = Lock()
_server: ThreadingHTTPServer | None = None
_thread: Thread | None = None


def site() -> DemoFixtureSite:
    """Start the loopback fixture server once and return its site handle."""
    global _server, _thread
    with _lock:
        if _server is None:
            _server = ThreadingHTTPServer(("127.0.0.1", 0), _FixtureHandler)
            _site.origin = f"http://127.0.0.1:{_server.server_port}"
            _thread = Thread(target=_server.serve_forever, args=(0.02,), daemon=True)
            _thread.start()
    return _site


def close_site() -> None:
    """Release the listening socket and join the serving thread on shutdown."""
    global _server, _thread
    with _lock:
        if _server is not None:
            _server.shutdown()
            _server.server_close()
            if _thread is not None:
                _thread.join()
            _server = _thread = None
            _site.origin = ""
