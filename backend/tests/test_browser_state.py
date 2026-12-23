from datetime import datetime, timedelta, timezone
from ipaddress import IPv4Address
import json
import os
import sys

import httpx
import pytest

from app.browser_state import BrowserState, load_test_session
from app.network import Budget, DependencyClient, Network
from app.policy import Blocked, Target
from app.scanner import strip_cookie


@pytest.mark.anyio
async def test_browser_session_is_first_party_and_passive_transport_stays_stateless():
    address = IPv4Address("192.0.0.10")
    primary = Target(httpx.URL("https://store.example/"), address)
    cdn = Target(httpx.URL("https://assets.store.example/"), address)
    seen = []

    async def respond(request):
        path = request.url.path
        seen.append((request.method, path, request.headers.get("cookie")))
        headers = {"Content-Type": "text/css"}
        if path == "/start":
            headers["Set-Cookie"] = "visit=diagnostic; Secure; HttpOnly; Path=/"
        return httpx.Response(200, headers=headers, stream=httpx.ByteStream(b"fixture"))

    options = {"transport": httpx.MockTransport(respond), "event_hooks": {"request": [strip_cookie]}}
    async with httpx.AsyncClient(**options) as first, httpx.AsyncClient(**options) as assets:
        scope = DependencyClient(cdn, assets, True)
        network = Network(primary, first, Budget(request_limit=60), via_proxy=True,
                          dependencies={"https://assets.store.example": scope},
                          browser_state=BrowserState("https://store.example"))
        await network.fetch("GET", "https://store.example/start")
        await network.fetch("GET", "https://store.example/read")
        await network.fetch("GET", "https://assets.store.example/theme.css", resource_type="stylesheet")
        with pytest.raises(Blocked, match="Only GET and HEAD"):
            await network.fetch("POST", "https://store.example/v1/dev_browser", resource_type="xhr")
        passive = Network(primary, first, via_proxy=True)
        await passive.fetch("GET", "https://store.example/passive")
        assert seen == [
            ("GET", "/start", None), ("GET", "/read", "visit=diagnostic"),
            ("GET", "/theme.css", None), ("GET", "/passive", None),
        ]


@pytest.mark.skipif(sys.platform == "win32", reason="Unix file permission bits (O_NOFOLLOW, chmod 0o600, st_mode & 0o077) do not apply on Windows.")
def test_operator_session_requires_private_file_exact_origin_and_short_expiry(tmp_path):
    site = "a" * 32
    name = tmp_path / f"{site}.json"
    payload = {
        "origin": "https://store.example",
        "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat(),
        "reviewed_requests": ["/staging/", "/public"],
        "cookies": [{"name": "test_session", "value": "disposable", "path": "/staging"}],
    }
    name.write_text(json.dumps(payload))
    name.chmod(0o600)
    state = load_test_session(tmp_path, site, "https://store.example")
    assert state.cookie_header(httpx.URL("https://store.example/staging/")) == "test_session=disposable"
    assert state.cookie_header(httpx.URL("https://assets.store.example/staging/")) is None
    assert state.cookie_header(httpx.URL("https://store.example/public")) is None
    with pytest.raises(Blocked, match="operator-reviewed"):
        state.cookie_header(httpx.URL("https://store.example/staging/?action=delete"))
    with pytest.raises(Blocked):
        load_test_session(tmp_path, site, "https://other.example")
    name.chmod(0o644)
    with pytest.raises(Blocked):
        load_test_session(tmp_path, site, "https://store.example")
    name.chmod(0o600)
    payload["expires_at"] = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    name.write_text(json.dumps(payload))
    with pytest.raises(Blocked):
        load_test_session(tmp_path, site, "https://store.example")


@pytest.mark.skipif(sys.platform != "win32", reason="Only Windows lacks os.O_NOFOLLOW.")
def test_load_test_session_fails_closed_on_unsupported_platform(tmp_path):
    site = "a" * 32
    name = tmp_path / f"{site}.json"
    payload = {
        "origin": "https://store.example",
        "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat(),
        "reviewed_requests": ["/staging/", "/public"],
        "cookies": [{"name": "test_session", "value": "disposable", "path": "/staging"}],
    }
    name.write_text(json.dumps(payload))
    name.chmod(0o600)
    with pytest.raises(Blocked, match="not supported on this platform"):
        load_test_session(tmp_path, site, "https://store.example")
