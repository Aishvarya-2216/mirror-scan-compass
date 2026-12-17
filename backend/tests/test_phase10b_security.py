"""Phase 10B security tests: SSRF, metadata, DNS rebinding, and redirect enforcement."""

import pytest

from app.egress_proxy import EgressBlockedError, EgressPolicy


def test_blocks_private_and_metadata_ips_from_dns() -> None:
    for bad_ip in ("127.0.0.1", "10.0.0.5", "192.168.1.10", "169.254.169.254", "168.63.129.16", "::1"):
        policy = EgressPolicy(resolver=lambda _h, _p, ip=bad_ip: [ip])
        with pytest.raises(EgressBlockedError):
            policy.validate_destination("https://example.com/")


def test_blocks_dns_rebinding_mixed_public_and_private() -> None:
    policy = EgressPolicy(resolver=lambda _h, _p: ["93.184.216.34", "169.254.169.254"])
    with pytest.raises(EgressBlockedError):
        policy.validate_destination("https://example.com/")


def test_allows_and_pins_public_ip_within_scope() -> None:
    policy = EgressPolicy(
        allowed_hosts=frozenset({"example.com"}),
        resolver=lambda _h, _p: ["93.184.216.34"],
    )
    decision = policy.validate_destination("https://example.com/docs")
    assert decision.host == "example.com"
    assert decision.port == 443
    assert decision.pinned_ip == "93.184.216.34"


def test_blocks_unsafe_redirect_and_out_of_scope_host() -> None:
    policy = EgressPolicy(
        allowed_hosts=frozenset({"example.com"}),
        resolver=lambda _h, _p: ["93.184.216.34"],
    )
    with pytest.raises(EgressBlockedError):
        policy.validate_redirect("http://169.254.169.254/latest/meta-data/")
    with pytest.raises(EgressBlockedError):
        policy.validate_redirect("https://evil.example.org/")


def test_fails_closed_when_dns_errors() -> None:
    def failing_resolver(_h: str, _p: int) -> list[str]:
        raise OSError("DNS unavailable")

    policy = EgressPolicy(resolver=failing_resolver)
    with pytest.raises(EgressBlockedError):
        policy.validate_destination("https://example.com/")


def test_running_egress_proxy_blocks_metadata_and_loopback() -> None:
    import asyncio
    from app.egress_proxy import serve_egress_proxy

    async def _run() -> None:
        policy = EgressPolicy(resolver=lambda h, _p: ["169.254.169.254"] if "meta" in h else ["127.0.0.1"])
        server = await serve_egress_proxy(host="127.0.0.1", port=0, policy=policy)
        port = server.sockets[0].getsockname()[1]
        try:
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            writer.write(b"CONNECT metadata.example.com:443 HTTP/1.1\r\nHost: metadata.example.com:443\r\n\r\n")
            await writer.drain()
            resp = await reader.read(1024)
            assert b"403 Forbidden" in resp
            writer.close()
        finally:
            server.close()
            await server.wait_closed()

    asyncio.run(_run())


def test_scoped_proxy_uses_signed_pin_and_hides_proxy_authorization(monkeypatch):
    import asyncio

    import httpx

    from app.egress_proxy import scoped_proxy, serve_egress_proxy

    async def check():
        dialed = []
        received = []

        async def fixture(reader, writer):
            received.append(await reader.readuntil(b"\r\n\r\n"))
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nOK")
            await writer.drain()
            writer.close()
            await writer.wait_closed()

        local_connect = asyncio.open_connection

        def no_dns(*_args):
            pytest.fail("A scan grant must not trigger a second DNS lookup.")

        key = "k" * 64
        monkeypatch.setenv("MIRROR_SERVICE_TOKEN", key)
        async with await asyncio.start_server(fixture, "127.0.0.1", 0) as upstream:
            upstream_port = upstream.sockets[0].getsockname()[1]

            async def connect(host, port):
                dialed.append((host, port))
                return await local_connect("127.0.0.1", upstream_port)

            monkeypatch.setattr(asyncio, "open_connection", connect)
            policy = EgressPolicy(resolver=no_dns)
            async with await serve_egress_proxy("127.0.0.1", 0, policy, key=key) as proxy:
                address = f"http://127.0.0.1:{proxy.sockets[0].getsockname()[1]}"
                grant = scoped_proxy(address, "http://fixture.example", "93.184.216.34")
                async with httpx.AsyncClient(proxy=grant, trust_env=False) as client:
                    refused = await client.get("http://outside.example/")
                    assert refused.status_code == 403
                    assert not dialed
                    ok = await client.get("http://fixture.example/document")
                    assert ok.status_code == 200 and ok.content == b"OK"
                assert dialed == [("93.184.216.34", 80)]
                assert received[0].startswith(b"GET /document HTTP/1.1\r\nHost: fixture.example\r\n")
                assert b"Authorization" not in received[0]

    asyncio.run(check())


@pytest.mark.anyio
@pytest.mark.parametrize("https", [False, True])
async def test_proxy_closes_upstream_at_cancellation_or_grant_expiry(monkeypatch, https):
    import asyncio
    from time import time

    key = "k" * 64
    pinned = "93.184.216.34"
    local_connect = asyncio.open_connection
    opened = asyncio.Event()
    closed = asyncio.Event()

    async def fixture(reader, writer):
        try:
            if not https:
                await reader.readuntil(b"\r\n\r\n")
            opened.set()
            assert await reader.read() == b""
        finally:
            writer.close()
            await writer.wait_closed()
            closed.set()

    async with await asyncio.start_server(fixture, "127.0.0.1", 0) as upstream:
        upstream_port = upstream.sockets[0].getsockname()[1]

        async def controlled_dial(host, port):
            assert (host, port) == (pinned, 443 if https else 80)
            return await local_connect("127.0.0.1", upstream_port)

        monkeypatch.setattr(asyncio, "open_connection", controlled_dial)
        origin = "https://fixture.example" if https else "http://fixture.example"
        method = "CONNECT fixture.example:443" if https else "GET http://fixture.example/"
        expiry = int(time()) + (2 if https else 15)
        from app.egress_proxy import _proxy_signature, serve_egress_proxy
        signature = _proxy_signature(key, origin, pinned, expiry)
        async with await serve_egress_proxy("127.0.0.1", 0, key=key) as proxy:
            reader, writer = await local_connect("127.0.0.1", proxy.sockets[0].getsockname()[1])
            try:
                writer.write((
                    f"{method} HTTP/1.1\r\nHost: fixture.example\r\n"
                    f"Proxy-Authorization: Mirror {pinned} {expiry} {signature}\r\n\r\n"
                ).encode())
                await writer.drain()
                await asyncio.wait_for(opened.wait(), 0.75)
                if https:
                    assert (await reader.readuntil(b"\r\n\r\n")).startswith(b"HTTP/1.1 200 ")
                    assert await asyncio.wait_for(reader.read(), 2.5) == b""
                else:
                    writer.close()
                await asyncio.wait_for(closed.wait(), 0.75)
            finally:
                writer.close()
                await writer.wait_closed()


@pytest.mark.anyio
async def test_live_network_renews_exact_scoped_client_and_keeps_one_budget():
    from ipaddress import IPv4Address
    import httpx

    from app.network import Budget, DependencyClient, Network
    from app.policy import Blocked, Target

    target = Target(httpx.URL("https://fixture.example/"), IPv4Address("93.184.216.34"))
    requests = []
    renewed = []

    def unused(_request):
        pytest.fail("The expiring lease must be replaced before it is reused.")

    def create():
        def handle(request):
            requests.append(str(request.url))
            return httpx.Response(200, stream=httpx.ByteStream(b"ok"), headers={"content-type": "text/plain"})

        client = httpx.AsyncClient(transport=httpx.MockTransport(handle), trust_env=False)
        renewed.append(client)
        return client

    async with httpx.AsyncClient(transport=httpx.MockTransport(unused), trust_env=False) as original:
        scope = DependencyClient(target, original, True, renew=create, renew_after=0)
        budget = Budget()
        network = Network(target, original, budget, via_proxy=True, primary_scope=scope)
        assert (await network.fetch("GET", "https://fixture.example/resource"))[2] == b"ok"
        assert budget.requests == 1 and budget.bytes_read == 2
        assert requests == ["https://fixture.example/resource"] and renewed[0].is_closed
        await network.close()
        with pytest.raises(Blocked):
            await network.fetch("GET", "https://fixture.example/resource")
    assert len(renewed) == 1
