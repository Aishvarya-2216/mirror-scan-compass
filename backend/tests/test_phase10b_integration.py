"""Phase 10B integration: dynamic authorisation, real resolvers, egress proxy.

Authorisation logic is tested with injected DNS (no internet needed). The
API tests drive the real FastAPI app and a real Chromium against a loopback
fixture server; only DNS *answers* are stubbed, at the same seams production
uses (system resolver / `Policy` resolver). Docker checks the optional proxy
with no external target by default.
"""

import asyncio
import ipaddress
import socket
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import httpx
import pytest

import app.egress_proxy as egress_proxy
import app.main as main_module
import app.policy as policy_module
import app.verification as verification_module
from app.main import create_app
from app.network import Network
from app.policy import Blocked, Policy, Target, parse_url
from app.verification import (
    VerificationUnavailableError,
    create_challenge,
    fetch_well_known,
    resolve_dns_txt,
    verify_challenge,
)

PUBLIC_IP = "93.184.216.34"


# --------------------------------------------------------------------------- #
# Policy.approve_dynamic — scan-specific authorisation, static list bypassed
# --------------------------------------------------------------------------- #


def _approve(resolver, url="https://example.com/docs", origin="https://example.com", host="example.com"):
    policy = Policy(frozenset(), None, resolver=resolver)
    return asyncio.run(
        policy.approve_dynamic(parse_url(url), registered_host=host, registered_origin=origin)
    )


def test_approve_dynamic_pins_public_ipv4_without_static_allowlist() -> None:
    target = _approve(lambda _h, _p: [PUBLIC_IP])
    assert target.address == ipaddress.IPv4Address(PUBLIC_IP)
    assert str(target.url) == "https://example.com/docs"


def test_approve_dynamic_prefers_ipv4_pin_when_v6_comes_first() -> None:
    target = _approve(
        lambda _h, _p: ["2606:2800:220:1:248:1893:1626:4878", PUBLIC_IP]
    )
    assert target.address == ipaddress.IPv4Address(PUBLIC_IP)


@pytest.mark.parametrize(
    "resolver",
    [
        lambda _h, _p: ["10.0.0.5"],
        lambda _h, _p: ["192.168.1.10"],
        lambda _h, _p: ["127.0.0.1"],
        lambda _h, _p: ["169.254.169.254"],
        lambda _h, _p: ["168.63.129.16"],
        lambda _h, _p: [PUBLIC_IP, "169.254.169.254"],  # rebinding: one bad answer poisons all
        lambda _h, _p: [],
    ],
)
def test_approve_dynamic_blocks_non_public_dns(resolver) -> None:
    with pytest.raises(Blocked):
        _approve(resolver)


def test_approve_dynamic_blocks_dns_failure_and_ipv6_only() -> None:
    def failing(_h: str, _p: int) -> list[str]:
        raise OSError("DNS unavailable")

    with pytest.raises(Blocked):
        _approve(failing)
    with pytest.raises(Blocked):
        _approve(lambda _h, _p: ["2606:2800:220:1:248:1893:1626:4878"])


def test_approve_dynamic_requires_registered_origin_and_host() -> None:
    with pytest.raises(Blocked, match="outside the registered origin"):
        _approve(lambda _h, _p: [PUBLIC_IP], origin="https://other.example")
    with pytest.raises(Blocked, match="outside the scan scope"):
        _approve(lambda _h, _p: [PUBLIC_IP], host="other.example")
    with pytest.raises(Blocked, match="outside the registered origin"):
        # Scheme downgrade is a different origin.
        _approve(lambda _h, _p: [PUBLIC_IP], url="http://example.com/", origin="https://example.com")


def test_approve_dynamic_allows_registered_http_origin() -> None:
    target = _approve(
        lambda _h, _p: [PUBLIC_IP],
        url="http://example.com/",
        origin="http://example.com",
    )
    assert target.address == ipaddress.IPv4Address(PUBLIC_IP)


# --------------------------------------------------------------------------- #
# Real DNS TXT resolver (dnspython seam) + verify_challenge defaults
# --------------------------------------------------------------------------- #


class _FakeRdata:
    def __init__(self, *parts: bytes) -> None:
        self.strings = parts


def test_resolve_dns_txt_joins_character_strings(monkeypatch) -> None:
    import dns.resolver

    def fake_resolve(self, name, rdtype, **kwargs):
        return [_FakeRdata(b"mirror-verify=abc", b"def"), _FakeRdata(b"other")]

    monkeypatch.setattr(dns.resolver.Resolver, "resolve", fake_resolve)
    assert resolve_dns_txt("_mirror-verification.example.com") == [
        "mirror-verify=abcdef",
        "other",
    ]


def test_system_dns_txt_nxdomain_is_empty_timeout_is_unavailable(monkeypatch) -> None:
    import dns.resolver

    def nxdomain(self, name, rdtype, **kwargs):
        raise dns.resolver.NXDOMAIN()

    monkeypatch.setattr(dns.resolver.Resolver, "resolve", nxdomain)
    assert verification_module._system_dns_txt("_mirror-verification.example.com", timeout=1) == []

    def timeout(self, name, rdtype, **kwargs):
        raise dns.resolver.Timeout()

    monkeypatch.setattr(dns.resolver.Resolver, "resolve", timeout)
    with pytest.raises(VerificationUnavailableError):
        verification_module._system_dns_txt("_mirror-verification.example.com", timeout=1)


def test_resolve_dns_txt_falls_back_to_doh_only_when_system_unavailable(monkeypatch) -> None:
    calls = {"doh": 0}

    def unavailable_system(_name, *, timeout):
        raise VerificationUnavailableError("no nameserver")

    def fake_doh(_name, *, timeout):
        calls["doh"] += 1
        return ["mirror-verify=from-doh"]

    monkeypatch.setattr(verification_module, "_system_dns_txt", unavailable_system)
    monkeypatch.setattr(verification_module, "_dns_over_https", fake_doh)
    assert resolve_dns_txt("_mirror-verification.example.com") == ["mirror-verify=from-doh"]
    assert calls["doh"] == 1

    # A definitive empty answer from the system resolver must not fall through.
    monkeypatch.setattr(verification_module, "_system_dns_txt", lambda _n, *, timeout: [])
    assert resolve_dns_txt("_mirror-verification.example.com") == []
    assert calls["doh"] == 1


def test_dns_over_https_parses_txt_and_nxdomain() -> None:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["params"] = dict(request.url.params)
        assert request.url.host == "dns.google"
        return httpx.Response(
            200,
            json={
                "Status": 0,
                "Answer": [
                    {"name": "_mirror-verification.example.com", "type": 16, "data": '"mirror-verify=abc"'},
                    {"name": "example.com", "type": 1, "data": "93.184.216.34"},
                ],
            },
        )

    records = verification_module._dns_over_https(
        "_mirror-verification.example.com", timeout=5, transport=httpx.MockTransport(handler)
    )
    assert records == ['"mirror-verify=abc"']
    assert seen["params"] == {"name": "_mirror-verification.example.com", "type": "TXT"}

    nxdomain = httpx.MockTransport(lambda request: httpx.Response(200, json={"Status": 3}))
    assert (
        verification_module._dns_over_https(
            "_mirror-verification.example.com", timeout=5, transport=nxdomain
        )
        == []
    )

    failing = httpx.MockTransport(lambda request: httpx.Response(500))
    with pytest.raises(VerificationUnavailableError):
        verification_module._dns_over_https(
            "_mirror-verification.example.com", timeout=5, transport=failing
        )


def test_verify_challenge_uses_real_resolver_by_default(monkeypatch) -> None:
    challenge = create_challenge("w" * 32, "example.com", "dns_txt")
    monkeypatch.setattr(
        verification_module, "resolve_dns_txt", lambda _name: [challenge.expected_record]
    )
    ok, message = verify_challenge(challenge)
    assert ok and message == "DNS TXT record verified."

    monkeypatch.setattr(verification_module, "resolve_dns_txt", lambda _name: [])
    ok, message = verify_challenge(challenge)
    assert not ok
    assert "Expected TXT record" in message
    assert "unavailable" not in message

    def unavailable(_name: str) -> list[str]:
        raise VerificationUnavailableError("no nameserver")

    monkeypatch.setattr(verification_module, "resolve_dns_txt", unavailable)
    ok, message = verify_challenge(challenge)
    assert not ok
    assert "unavailable" in message


# --------------------------------------------------------------------------- #
# Well-known fetcher: DNS-pinned HTTPS, private answers refused pre-connect
# --------------------------------------------------------------------------- #


def _fake_getaddrinfo(ip: str):
    def lookup(host, port, family=None, type=None, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))]

    return lookup


def test_fetch_well_known_pins_public_ip_and_sends_sni(monkeypatch) -> None:
    monkeypatch.setattr(
        egress_proxy.socket, "getaddrinfo", _fake_getaddrinfo(PUBLIC_IP)
    )
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["host_header"] = request.headers.get("host")
        seen["sni"] = request.extensions.get("sni_hostname")
        return httpx.Response(200, content=b"mirror-verify=tok-123\n")

    body = fetch_well_known(
        "https://example.com/.well-known/mirror-verification.txt",
        transport=httpx.MockTransport(handler),
    )
    assert body == "mirror-verify=tok-123\n"
    assert seen["url"].startswith(f"https://{PUBLIC_IP}/")
    assert seen["host_header"] == "example.com"
    assert seen["sni"] == "example.com"


def test_fetch_well_known_refuses_private_resolution_before_connecting(monkeypatch) -> None:
    monkeypatch.setattr(
        egress_proxy.socket, "getaddrinfo", _fake_getaddrinfo("127.0.0.1")
    )
    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, content=b"mirror-verify=tok")

    with pytest.raises(VerificationUnavailableError):
        fetch_well_known(
            "https://example.com/.well-known/mirror-verification.txt",
            transport=httpx.MockTransport(handler),
        )
    assert not called


def test_verify_challenge_well_known_with_default_fetcher(monkeypatch) -> None:
    monkeypatch.setattr(
        egress_proxy.socket, "getaddrinfo", _fake_getaddrinfo(PUBLIC_IP)
    )
    challenge = create_challenge("w" * 32, "example.com", "well_known")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=f"{challenge.expected_record}\n".encode())

    fetch = lambda url: fetch_well_known(url, transport=httpx.MockTransport(handler))  # noqa: E731
    ok, message = verify_challenge(challenge, http_fetch=fetch)
    assert ok and "verified" in message


# --------------------------------------------------------------------------- #
# Default resolver: system DNS first, DoH via egress proxy on internal nets
# --------------------------------------------------------------------------- #


def test_doh_ip_addresses_parses_a_and_aaaa() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.params["type"] == "A":
            return httpx.Response(
                200, json={"Status": 0, "Answer": [{"type": 1, "data": PUBLIC_IP}]}
            )
        return httpx.Response(
            200,
            json={
                "Status": 0,
                "Answer": [{"type": 28, "data": "2606:2800:220:1:248:1893:1626:4878"}],
            },
        )

    addresses = egress_proxy._doh_ip_addresses(
        "example.com", proxy_url=None, transport=httpx.MockTransport(handler)
    )
    assert addresses == [PUBLIC_IP, "2606:2800:220:1:248:1893:1626:4878"]


def test_default_resolver_uses_doh_through_proxy_when_configured(monkeypatch) -> None:
    monkeypatch.setenv("MIRROR_EGRESS_PROXY_URL", "http://egress-proxy:8888")
    seen: dict[str, object] = {}

    def fake_doh(host, *, proxy_url, transport=None):
        seen["proxy_url"] = proxy_url
        return [PUBLIC_IP]

    def forbidden_getaddrinfo(*args, **kwargs):
        raise AssertionError("system DNS must not be consulted before DoH when a proxy is set")

    monkeypatch.setattr(egress_proxy, "_doh_ip_addresses", fake_doh)
    monkeypatch.setattr(egress_proxy.socket, "getaddrinfo", forbidden_getaddrinfo)
    assert egress_proxy.default_dns_resolver("example.com", 443) == [PUBLIC_IP]
    assert seen["proxy_url"] == "http://egress-proxy:8888"


def test_default_resolver_falls_back_to_doh_when_system_dns_fails(monkeypatch) -> None:
    monkeypatch.delenv("MIRROR_EGRESS_PROXY_URL", raising=False)
    seen: dict[str, object] = {}

    def fake_doh(host, *, proxy_url, transport=None):
        seen["proxy_url"] = proxy_url
        return [PUBLIC_IP]

    def failing_getaddrinfo(*args, **kwargs):
        raise OSError("Name or service not known")

    monkeypatch.setattr(egress_proxy, "_doh_ip_addresses", fake_doh)
    monkeypatch.setattr(egress_proxy.socket, "getaddrinfo", failing_getaddrinfo)
    assert egress_proxy.default_dns_resolver("example.com", 443) == [PUBLIC_IP]
    assert seen["proxy_url"] is None


def test_default_resolver_prefers_system_dns_when_no_proxy(monkeypatch) -> None:
    monkeypatch.delenv("MIRROR_EGRESS_PROXY_URL", raising=False)
    monkeypatch.setattr(
        egress_proxy,
        "_doh_ip_addresses",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("DoH must not be consulted")),
    )
    monkeypatch.setattr(
        egress_proxy.socket,
        "getaddrinfo",
        lambda host, port, type=None: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", (PUBLIC_IP, port))
        ],
    )
    assert egress_proxy.default_dns_resolver("example.com", 443) == [PUBLIC_IP]


# --------------------------------------------------------------------------- #
# Network fetch: pinned direct vs proxied host request
# --------------------------------------------------------------------------- #


def test_network_fetch_direct_uses_pinned_ip_with_sni() -> None:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["host"] = request.url.host
        seen["sni"] = request.extensions.get("sni_hostname")
        return httpx.Response(200, stream=httpx.ByteStream(b"ok"))

    async def _run() -> None:
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler), trust_env=False)
        async with client:
            network = Network(
                Target(parse_url("https://example.com/"), ipaddress.IPv4Address(PUBLIC_IP)),
                client,
            )
            status, _, body = await network.fetch("GET", "https://example.com/")
        assert (status, body) == (200, b"ok")

    asyncio.run(_run())
    assert seen == {"host": PUBLIC_IP, "sni": "example.com"}


def test_network_fetch_via_proxy_keeps_real_host() -> None:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["host"] = request.url.host
        return httpx.Response(200, stream=httpx.ByteStream(b"ok"))

    async def _run() -> None:
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler), trust_env=False)
        async with client:
            network = Network(
                Target(parse_url("https://example.com/"), ipaddress.IPv4Address(PUBLIC_IP)),
                client,
                via_proxy=True,
            )
            status, _, body = await network.fetch("GET", "https://example.com/")
        assert (status, body) == (200, b"ok")

    asyncio.run(_run())
    assert seen["host"] == "example.com"


# --------------------------------------------------------------------------- #
# API integration: register -> verify -> inspect with real Chromium
# --------------------------------------------------------------------------- #

INDEX_HTML = b'<title>Fixture Home</title><a href="/details.html">Details</a>'
DETAILS_HTML = b"<title>Details</title><p>detail page</p>"


class _FixtureHandler(BaseHTTPRequestHandler):
    def log_message(self, *args) -> None:  # noqa: D102
        pass

    def do_GET(self) -> None:
        redirects = {"/redirect": "/details.html", "/catalog": "/catalog/home?tab=main"}
        if self.path in redirects:
            self.send_response(302)
            self.send_header("Location", redirects[self.path])
            self.end_headers()
            return
        documents = {
            "/": INDEX_HTML,
            "/details.html": DETAILS_HTML,
            "/catalog/home?tab=main": b'<title>Catalog</title><a href="/catalog/section">Section</a>',
            "/catalog/section": (
                b'<title>Section</title><a href="/catalog/home?tab=main">Overview</a>'
                b'<a href="/catalog/home?tab=featured">Featured</a>'
            ),
            "/catalog/home?tab=featured": b"<title>Featured</title><p>Featured items</p>",
        }
        body = documents.get(self.path, b"nf")
        self.send_response(200 if self.path in documents else 404)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def _start_fixture() -> tuple[ThreadingHTTPServer, str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _FixtureHandler)
    Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_port}"


def _api_app(tmp_path: Path, monkeypatch, *, egress: bool) -> object:
    monkeypatch.setenv("MIRROR_DYNAMIC_STATE", str(tmp_path / "registry.db"))
    monkeypatch.setenv("MIRROR_OWNER", "owner")
    if egress:
        monkeypatch.setenv("MIRROR_DYNAMIC_EGRESS", "1")
    else:
        monkeypatch.delenv("MIRROR_DYNAMIC_EGRESS", raising=False)
    return create_app()


def _headers() -> dict[str, str]:
    return {"host": "127.0.0.1:8000"}


def _fake_approve_dynamic_factory(fixture_origin: str):
    async def fake(self, url, *, registered_host, registered_origin):
        return Target(httpx.URL(fixture_origin), ipaddress.IPv4Address("127.0.0.1"))

    return fake


def test_dynamic_inspect_disabled_without_egress_flag(tmp_path: Path, monkeypatch) -> None:
    app = _api_app(tmp_path, monkeypatch, egress=False)

    async def _run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as client:
            reg = await client.post(
                "/api/v1/registry/register",
                json={"url": "https://example.com/", "requested_mode": "public_passive"},
                headers=_headers(),
            )
            assert reg.status_code == 200
            inspected = await client.post(
                "/api/v1/registry/inspect",
                json={"id": reg.json()["id"], "mobile": False, "generate_tests": False, "permission_confirmed": True},
                headers=_headers(),
            )
            assert inspected.status_code == 403
            assert "disabled on this deployment" in inspected.json()["detail"]

    asyncio.run(_run())


@pytest.mark.skipif(
    sys.platform == "win32",
    reason="Headless Chromium spawn is unavailable on this Windows host "
    "(pre-existing: tests/test_browser.py fails the same way). Runs in Linux CI.",
)
def test_dynamic_inspect_public_passive_and_verified_owner(tmp_path: Path, monkeypatch) -> None:
    server, fixture_origin = _start_fixture()
    try:
        app = _api_app(tmp_path, monkeypatch, egress=True)
        # Cold Chromium start on a developer machine can exceed the 15s
        # production scan deadline; the wiring under test is unaffected.
        monkeypatch.setattr(main_module, "SCAN_TIMEOUT_SECONDS", 120)
        monkeypatch.setattr(
            Policy, "approve_dynamic", _fake_approve_dynamic_factory(fixture_origin)
        )
        expected: dict[str, str] = {}
        monkeypatch.setattr(
            verification_module,
            "resolve_dns_txt",
            lambda name: [expected["record"]] if "record" in expected else [],
        )

        async def _run() -> None:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://127.0.0.1:8000"
            ) as client:
                reg = await client.post(
                    "/api/v1/registry/register",
                    json={"url": "https://example.com/", "requested_mode": "public_passive"},
                    headers=_headers(),
                )
                assert reg.status_code == 200
                site_id = reg.json()["id"]

                denied = await client.post("/api/v1/registry/inspect", json={"id": site_id})
                assert denied.status_code == 403 and "permission" in denied.json()["detail"]
                # 1) A consented public site can inspect multiple routes and resume without ownership.
                inspected = await client.post(
                    "/api/v1/registry/inspect",
                    json={"id": site_id, "permission_confirmed": True, "max_pages": 1},
                    headers=_headers(),
                )
                assert inspected.status_code == 200, inspected.text
                report = inspected.json()
                assert report["page"]["title"] == "Fixture Home"
                assert report["screenshot_base64"]

                assert report["coverage"]["visited_pages"] == 1
                assert report["coverage"]["complete"] is False
                cursor = report["resume_token"]
                assert cursor
                denied_resume = await client.post(
                    "/api/v1/registry/inspect", json={"id": site_id, "resume_token": cursor}, headers=_headers(),
                )
                assert denied_resume.status_code == 403
                invalid_resume = await client.post(
                    "/api/v1/registry/inspect",
                    json={"id": site_id, "resume_token": "a" * 32, "permission_confirmed": True},
                    headers=_headers(),
                )
                assert invalid_resume.status_code == 409
                resumed_scan = await client.post(
                    "/api/v1/registry/inspect",
                    json={"id": site_id, "resume_token": cursor, "permission_confirmed": True, "max_pages": 1},
                    headers=_headers(),
                )
                assert resumed_scan.status_code == 200, resumed_scan.text
                continued = resumed_scan.json()
                assert continued["coverage"]["visited_pages"] == 2
                assert continued["coverage"]["complete"] is True
                assert continued["resume_token"] is None
                assert continued["requests_used"] == 2
                assert continued["routes"][0]["screenshot_jpeg"]
                assert continued["routes"][0]["rendering"]["status"] == "settled"

                # 2) Owners retain the same passive capabilities after verification.
                challenge = await client.post(
                    "/api/v1/registry/verify/start",
                    json={"id": site_id, "method": "dns_txt"},
                    headers=_headers(),
                )
                assert challenge.status_code == 200
                expected["record"] = challenge.json()["expected_record"]

                completed = await client.post(
                    "/api/v1/registry/verify/complete",
                    json={"id": site_id},
                    headers=_headers(),
                )
                assert completed.status_code == 200
                assert completed.json()["verified"] is True
                assert completed.json()["website"]["permitted_mode"] == "verified_owner"

                inspected = await client.post(
                    "/api/v1/registry/inspect",
                    json={"id": site_id, "mobile": False, "generate_tests": False, "permission_confirmed": True},
                    headers=_headers(),
                )
                assert inspected.status_code == 200, inspected.text
                report = inspected.json()
                assert [node["state"] for node in report["graph"]["nodes"]] == ["scanned", "scanned"]
                assert report["graph"]["nodes"][1]["url"].endswith("/details.html")
                assert report["requests_used"] == 2

        asyncio.run(_run())
    finally:
        server.shutdown()
        server.server_close()


def test_dynamic_inspect_blocks_private_dns_through_api(tmp_path: Path, monkeypatch) -> None:
    app = _api_app(tmp_path, monkeypatch, egress=True)
    monkeypatch.setattr(
        policy_module, "default_dns_resolver", lambda _h, _p: ["10.0.0.5"]
    )

    async def _run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as client:
            reg = await client.post(
                "/api/v1/registry/register",
                json={"url": "https://example.com/", "requested_mode": "public_passive"},
                headers=_headers(),
            )
            assert reg.status_code == 200
            inspected = await client.post(
                "/api/v1/registry/inspect",
                json={"id": reg.json()["id"], "mobile": False, "generate_tests": False, "permission_confirmed": True},
                headers=_headers(),
            )
            assert inspected.status_code == 403
            assert "non-public" in inspected.json()["detail"]

    asyncio.run(_run())


def test_verify_complete_messages_are_accurate(tmp_path: Path, monkeypatch) -> None:
    app = _api_app(tmp_path, monkeypatch, egress=True)
    state: dict[str, object] = {"mode": "empty"}

    def fake_resolver(_name: str) -> list[str]:
        if state["mode"] == "raise":
            raise VerificationUnavailableError("no nameserver")
        return []

    monkeypatch.setattr(verification_module, "resolve_dns_txt", fake_resolver)

    async def _run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as client:
            reg = await client.post(
                "/api/v1/registry/register",
                json={"url": "https://example.com/", "requested_mode": "public_passive"},
                headers=_headers(),
            )
            site_id = reg.json()["id"]
            started = await client.post(
                "/api/v1/registry/verify/start",
                json={"id": site_id, "method": "dns_txt"},
                headers=_headers(),
            )
            assert started.status_code == 200

            # Record absent: accurate expected-record guidance, no "unavailable".
            completed = await client.post(
                "/api/v1/registry/verify/complete", json={"id": site_id}, headers=_headers()
            )
            assert completed.status_code == 200
            body = completed.json()
            assert body["verified"] is False
            assert "Expected TXT record" in body["message"]
            assert "unavailable" not in body["message"]

            # Resolver itself failing: accurately reported as unavailable.
            state["mode"] = "raise"
            completed = await client.post(
                "/api/v1/registry/verify/complete", json={"id": site_id}, headers=_headers()
            )
            assert completed.json()["verified"] is False
            assert "unavailable" in completed.json()["message"]

    asyncio.run(_run())


def test_dynamic_inspect_unknown_website_is_404(tmp_path: Path, monkeypatch) -> None:
    app = _api_app(tmp_path, monkeypatch, egress=True)

    async def _run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as client:
            inspected = await client.post(
                "/api/v1/registry/inspect",
                json={"id": "0" * 32, "mobile": False, "generate_tests": False},
                headers=_headers(),
            )
            assert inspected.status_code == 404

    asyncio.run(_run())

def test_following_a_same_origin_document_redirect_renders_the_final_page() -> None:
    from app.inspection import inspect_root

    server, fixture_origin = _start_fixture()
    target = Target(parse_url(fixture_origin + "/redirect"), ipaddress.IPv4Address("127.0.0.1"))
    try:
        report = asyncio.run(inspect_root(target, follow_redirects=True, generate_tests=True))
        assert report.page.url == fixture_origin + "/details.html"
        assert report.page.title == "Details"
        assert report.requests_used == 2
        assert report.suite is None
        assert report.unsupported_checks == ["To export a test, inspect the final entry URL directly."]
    finally:
        server.shutdown()
        server.server_close()


def test_redirected_entry_backlink_uses_same_route_across_crawl_batches() -> None:
    from app.inspection import CrawlCheckpoint, inspect_root

    server, fixture_origin = _start_fixture()
    target = Target(parse_url(fixture_origin + "/catalog"), ipaddress.IPv4Address("127.0.0.1"))
    async def run() -> None:
        checkpoint = CrawlCheckpoint()
        settings = dict(
            follow_redirects=True, follow_links=True, adaptive_rendering=True,
            max_depth=2, checkpoint=checkpoint,
        )
        first = await inspect_root(target, max_pages=1, **settings)
        assert first.coverage.visited_pages == 1 and checkpoint.has_pending
        final = await inspect_root(target, max_pages=2, **settings)
        assert final.coverage.complete and not checkpoint.has_pending
        assert [(node.url.removeprefix(fixture_origin), node.depth) for node in final.graph.nodes] == [
            ("/catalog/home?tab=main", 0),
            ("/catalog/section", 1),
            ("/catalog/home?tab=featured", 2),
        ]

    try:
        asyncio.run(run())
    finally:
        server.shutdown()
        server.server_close()
