"""Offline owner acceptance inside a disposable, network-less Linux container.

Only DNS and the TLS transport are synthetic. The ASGI application, grant
decisions, routing, Chromium, detection and generation all run normally.
"""

import asyncio
import base64
import json
import os
import secrets
import socket
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx

ORIGIN = "https://project.example"
PIN = "93.184.216.34"


async def main(folder: Path):
    assert os.getuid() == 10001 and os.environ["MIRROR_CLOUD"] == "1"
    token = secrets.token_hex(32)
    grants = folder / "decisions.json"
    os.environ.update(
        MIRROR_OWNER="test",
        MIRROR_SERVICE_TOKEN=token,
        MIRROR_STATE=str(folder / "state.json"),
        MIRROR_DYNAMIC_STATE=str(folder / "dynamic.db"),
        MIRROR_GRANTS=str(grants),
        MIRROR_ALLOWED_ORIGINS=ORIGIN,
        MIRROR_EGRESS_IPV4=PIN,
    )
    from app.main import app

    requests = []

    async def resolve(host, *_args, **_kwargs):
        assert host == "project.example"
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (PIN, 0))]

    async def transport(_self, request):
        assert request.url.host == PIN and request.headers["host"] == "project.example"
        assert request.extensions["sni_hostname"] == "project.example"
        assert request.method == "GET"
        assert (
            "authorization" not in request.headers and "cookie" not in request.headers
        )
        requests.append(request.url.path)
        if request.url.path == "/":
            body = b"""<meta name="viewport" content="width=device-width, initial-scale=1">
            <title>Connecting</title><h1>Dashboard</h1>
            <a href="/unvisited?fixture_secret=redact">Next</a>
            <button onclick="fetch('/write')">Save</button>
            <script src="/ui.js"></script>"""
            mime = "text/html"
        else:
            assert request.url.path == "/ui.js"
            body = b"""setTimeout(() => {
                document.title = "Dashboard ready";
                document.querySelector('h1').style.width = "900px";
            }, 80);"""
            mime = "application/javascript"
        return httpx.Response(
            200,
            headers={"content-type": mime, "set-cookie": "fixture_secret=redact"},
            stream=httpx.ByteStream(body),
        )

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://127.0.0.1",
        headers={"Authorization": "Bearer " + token},
    ) as api:
        root = "/api/v1/sites"
        row = (await api.post(root + "/add", json={"origin": ORIGIN})).json()[0]
        key = {"id": row["id"]}
        assert (await api.post(root + "/inspect", json=key)).status_code == 403
        grants.write_text(
            json.dumps(
                [
                    {
                        **key,
                        "origin": ORIGIN,
                        "owner": "test",
                        "reference": "fixture",
                        "scope": "passive-root",
                        "expires_at": (
                            datetime.now(timezone.utc) + timedelta(hours=1)
                        ).isoformat(),
                    }
                ]
            )
        )
        assert (await api.get(root)).json()[0]["status"] == "approved"
        with (
            patch.object(asyncio.get_running_loop(), "getaddrinfo", resolve),
            patch.object(httpx.AsyncHTTPTransport, "handle_async_request", transport),
        ):
            response = await api.post(
                root + "/inspect", json={**key, "mobile": True, "generate_tests": True}
            )
        assert response.status_code == 200, response.status_code
        data = response.json()
        assert requests == ["/", "/ui.js"]
        assert (
            data["page"]["title"] == "Dashboard ready"
            and data["page"]["status_code"] == 200
        )
        assert (
            len(data["graph"]["edges"]) == 1
            and data["graph"]["nodes"][1]["state"] == "discovered"
        )
        assert base64.b64decode(data["screenshot_base64"]).startswith(b"\x89PNG")
        assert (
            data["suite"]["generated"] == 1
            and data["suite"]["tests"][0]["category"] == "mobile_overflow"
        )
        assert (
            "fixture_secret" not in data["suite"]["playwright_source"]
            and token not in response.text
        )
        assert (await api.post(root + "/revoke", json=key)).json() == []
        assert (await api.post(root + "/inspect", json=key)).status_code == 403
        print(
            "Verified isolated fixture grant, pinned requests, hydration, mobile overflow, PNG, graph, generation and revocation."
        )


with TemporaryDirectory() as directory:
    asyncio.run(main(Path(directory)))
