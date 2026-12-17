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
