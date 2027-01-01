"""Security checks with synthetic DNS answers and an in-memory HTTP transport."""

import asyncio
import socket
from unittest.mock import AsyncMock

import httpx
import pytest

from app import network
from app.policy import Blocked, Policy, parse_url

APPROVED = "https://site.invalid"


@pytest.mark.parametrize(
    "url",
    [
        "javascript:void(0)",
        "http:///no-host",
        "https://two..dots.invalid/",
        "https://-invalid.example/",
        "http://localhost:65536",
        "https://@site.invalid/",
        "https://site.invalid\\@other.invalid",
        "https://site.invalid\n/path",
        "https://[::1]/",
        "http://127.0.0.01/",
        "https://%73ite.invalid/",
    ],
)
def test_rejects_ambiguous_or_unsupported_urls(url):
    with pytest.raises(ValueError, match=r"Invalid|Expected"):
        parse_url(url)


@pytest.mark.parametrize(
    ("setting", "value"),
    [
        ("MIRROR_ALLOWED_ORIGINS", "https://*.invalid"),
        ("MIRROR_ALLOWED_ORIGINS", APPROVED + "/path"),
        ("MIRROR_ALLOWED_ORIGINS", APPROVED + "/restricted/.."),
        ("MIRROR_ALLOWED_ORIGINS", APPROVED + "?query=1"),
        ("MIRROR_FIXTURE_PORT", "80"),
        ("MIRROR_FIXTURE_PORT", "65536"),
    ],
)
def test_invalid_server_settings_fail_closed(monkeypatch, setting, value):
    monkeypatch.setenv(setting, value)
    with pytest.raises(ValueError, match=setting):
        Policy.from_env()


@pytest.mark.anyio
async def test_only_exact_origins_are_considered_before_dns(monkeypatch):
    monkeypatch.setenv("MIRROR_ALLOWED_ORIGINS", APPROVED)
    monkeypatch.setenv("MIRROR_FIXTURE_PORT", "8766")
    policy = Policy.from_env()
    resolver = AsyncMock()
    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", resolver)
    for url in [
        "https://site.invalid.other.invalid/",
        "http://site.invalid/",
        "https://site.invalid:8443/",
        "http://localhost:8766/",
        "http://127.0.0.1:8767/",
        "http://2130706433:8766/",
        "https://127.0.0.1:8766/",
    ]:
        with pytest.raises(Blocked):
            await policy.approve(parse_url(url))
    await policy.approve(parse_url("http://127.0.0.1:8766/"))
    resolver.assert_not_awaited()


@pytest.mark.anyio
async def test_general_allowlist_cannot_enable_loopback(monkeypatch):
    url = "http://127.0.0.1:8766"
    monkeypatch.setenv("MIRROR_ALLOWED_ORIGINS", url)
    with pytest.raises(Blocked):
        await Policy.from_env().approve(parse_url(url))


def records(*addresses):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 0)) for ip in addresses]


@pytest.mark.anyio
@pytest.mark.parametrize(
    "address",
    [
        "0.0.0.0",
        "10.0.0.1",
        "127.0.0.1",
        "169.254.169.254",
        "168.63.129.16",
        "100.64.0.1",
        "172.16.0.1",
        "192.168.0.1",
        "224.0.0.1",
        "255.255.255.255",
    ],
)
async def test_one_unsafe_dns_answer_blocks_the_entire_scan(address, monkeypatch):
    policy = Policy(frozenset([APPROVED]), None)
    resolver = AsyncMock(return_value=records("93.184.216.34", address))
    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", resolver)
    with pytest.raises(Blocked):
        await policy.approve(parse_url(APPROVED))


@pytest.mark.anyio
async def test_pins_address_for_all_requests_and_preserves_tls_hostname(monkeypatch):
    monkeypatch.setenv("MIRROR_ALLOWED_ORIGINS", APPROVED + ",https://other.invalid")
    resolver = AsyncMock(side_effect=[records("93.184.216.34"), records("127.0.0.1")])
    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", resolver)
    target = await Policy.from_env().approve(parse_url(APPROVED + "/"))
    calls = []

    def check_connection(request):
        calls.append(str(request.url))
        assert request.headers["host"] == "site.invalid"
        assert request.extensions["sni_hostname"] == "site.invalid"
        return httpx.Response(200, stream=httpx.ByteStream(b"content"))

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(check_connection)
    ) as client:
        gateway = network.Network(target, client)
        await gateway.fetch("GET", APPROVED + "/")
        await gateway.fetch("GET", APPROVED + "/asset")
        with pytest.raises(Blocked):
            await gateway.fetch("GET", "https://other.invalid/")
        with pytest.raises(Blocked):
            await gateway.fetch("POST", APPROVED)
        with pytest.raises(Blocked):
            await gateway.fetch("GET", "file:///tmp/file")
    resolver.assert_awaited_once()
    assert calls == ["https://93.184.216.34/", "https://93.184.216.34/asset"]


@pytest.mark.anyio
async def test_compressed_payload_is_refused_before_decoding(sites):
    approved, _ = sites
    target = await Policy.from_env().approve(parse_url(approved.origin))

    def compressed(request):
        assert request.headers["accept-encoding"] == "identity"
        return httpx.Response(
            200, headers={"Content-Encoding": "gzip"}, stream=httpx.ByteStream(b"")
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(compressed)) as client:
        with pytest.raises(Blocked, match="Compressed"):
            await network.Network(target, client).fetch("GET", approved.origin)


@pytest.mark.anyio
async def test_network_budgets_do_not_stop_a_full_scan(sites, monkeypatch):
    """Full scan: an aggregate request count never stops a scan mid-way."""
    approved, _ = sites
    target = await Policy.from_env().approve(parse_url(approved.origin))
    async with httpx.AsyncClient(trust_env=False) as client:
        gateway = network.Network(target, client)
        monkeypatch.setattr(network, "MAX_REQUESTS", 1)
        await gateway.fetch("GET", approved.origin)
        # The second request still goes out: the full scan is not capped by the
        # aggregate request count.
        await gateway.fetch("GET", approved.origin + "/another")
        assert approved.hits == ["/", "/another"]


@pytest.mark.anyio
@pytest.mark.parametrize("limit", ["MAX_RESOURCE_BYTES", "MAX_SCAN_BYTES"])
async def test_streaming_size_limits(sites, monkeypatch, limit):
    approved, _ = sites
    target = await Policy.from_env().approve(parse_url(approved.origin))
    async with httpx.AsyncClient(trust_env=False) as client:
        gateway = network.Network(target, client)
        monkeypatch.setattr(network, limit, 10)
        with pytest.raises(Blocked):
            await gateway.fetch("GET", approved.origin)
