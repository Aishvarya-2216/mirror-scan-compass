"""Policy-enforcing outbound egress validator and DNS-pinned connection guard."""

from __future__ import annotations

import asyncio
import ipaddress
import os
import socket
from dataclasses import dataclass
from typing import Callable

import httpx

from .url_safety import UnsafeUrlError, canonicalise_public_url, is_public_ip


class EgressBlockedError(PermissionError):
    """Raised when an outbound connection violates MIRROR's egress policy."""


@dataclass(frozen=True, slots=True)
class EgressDecision:
    host: str
    port: int
    pinned_ip: str
    # First validated IPv4 address, when the host publishes one. The scan
    # pipeline pins IPv4 (its `Target` type), so a host whose records are
    # ordered IPv6-first still yields a usable pin instead of failing on the
    # first record's family.
    pinned_ipv4: str | None = None


def _doh_ip_addresses(
    host: str, *, proxy_url: str | None, transport: httpx.BaseTransport | None = None
) -> list[str]:
    """A/AAAA answers from DNS-over-HTTPS, via the egress proxy when set.

    Raises `OSError` when the lookup cannot complete; returns [] for
    NXDOMAIN/NODATA so callers can distinguish "does not resolve" from
    "resolver failed".
    """
    addresses: list[str] = []
    try:
        with httpx.Client(
            timeout=10.0,
            follow_redirects=False,
            trust_env=False,
            proxy=proxy_url,
            transport=transport,
        ) as client:
            for record_type, expected in (("A", 1), ("AAAA", 28)):
                response = client.get(
                    "https://dns.google/resolve",
                    params={"name": host, "type": record_type},
                    headers={"Accept": "application/dns-json"},
                )
                if response.status_code != 200:
                    raise OSError(
                        f"DNS-over-HTTPS lookup for '{host}' returned HTTP {response.status_code}."
                    )
                payload = response.json()
                if payload.get("Status") == 3:  # NXDOMAIN
                    continue
                if payload.get("Status") != 0:
                    raise OSError(
                        f"DNS-over-HTTPS lookup for '{host}' returned status {payload.get('Status')!r}."
                    )
                for answer in payload.get("Answer") or []:
                    data = answer.get("data")
                    if answer.get("type") == expected and isinstance(data, str):
                        addresses.append(data)
    except (httpx.HTTPError, ValueError) as exc:
        raise OSError(f"DNS-over-HTTPS lookup failed for '{host}'.") from exc
    return addresses


def default_dns_resolver(host: str, port: int) -> list[str]:
    """Resolve `host` to IP strings, preferring system DNS.

    On the scanner's internal-only network the embedded Docker DNS may not
    forward public queries at all (observed in CI: `getaddrinfo` fails for
    public names). When an egress proxy is configured it is also the
    sanctioned DNS path, so query DNS-over-HTTPS through it first; without
    a proxy, fall back to direct DNS-over-HTTPS only if system DNS fails.
    Raises `OSError` when no path can answer.
    """
    proxy_url = os.getenv("MIRROR_EGRESS_PROXY_URL", "").strip() or None
    if proxy_url:
        return _doh_ip_addresses(host, proxy_url=proxy_url)
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        return _doh_ip_addresses(host, proxy_url=None)
    ips: list[str] = []
    for info in infos:
        sockaddr = info[4]
        if sockaddr:
            ips.append(str(sockaddr[0]))
    if ips:
        return ips
    return _doh_ip_addresses(host, proxy_url=None)


class EgressPolicy:
    """Fail-closed outbound policy enforcing public-only, DNS-pinned destinations."""

    def __init__(
        self,
        *,
        allowed_hosts: frozenset[str] | None = None,
        resolver: Callable[[str, int], list[str]] = default_dns_resolver,
    ) -> None:
        self.allowed_hosts = allowed_hosts
        self.resolver = resolver

    def validate_destination(
        self, raw_url: str, *, require_https: bool = False
    ) -> EgressDecision:
        try:
            canonical = canonicalise_public_url(raw_url, require_https=require_https)
        except UnsafeUrlError as exc:
            raise EgressBlockedError(str(exc)) from exc

        if self.allowed_hosts is not None and canonical.host not in self.allowed_hosts:
            raise EgressBlockedError(f"Host '{canonical.host}' is outside the scan scope.")

        port = 443 if canonical.scheme == "https" else 80
        try:
            resolved = self.resolver(canonical.host, port)
        except OSError as exc:
            raise EgressBlockedError(f"DNS resolution failed for '{canonical.host}'.") from exc

        if not resolved:
            raise EgressBlockedError(f"No IP addresses resolved for '{canonical.host}'.")

        pinned: str | None = None
        pinned_ipv4: str | None = None
        for raw_ip in resolved:
            try:
                ip = ipaddress.ip_address(raw_ip)
            except ValueError as exc:
                raise EgressBlockedError(f"Invalid resolved IP '{raw_ip}'.") from exc
            if not is_public_ip(ip):
                raise EgressBlockedError(
                    f"Blocked non-public or metadata IP '{raw_ip}' for '{canonical.host}'."
                )
            if pinned is None:
                pinned = str(ip)
            if pinned_ipv4 is None and isinstance(ip, ipaddress.IPv4Address):
                pinned_ipv4 = str(ip)

        assert pinned is not None
        return EgressDecision(
            host=canonical.host, port=port, pinned_ip=pinned, pinned_ipv4=pinned_ipv4
        )

    def validate_redirect(
        self, location: str, *, require_https: bool = False
    ) -> EgressDecision:
        return self.validate_destination(location, require_https=require_https)


async def _relay(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while True:
            chunk = await reader.read(16384)
            if not chunk:
                break
            writer.write(chunk)
            await writer.drain()
    except (OSError, asyncio.CancelledError):
        pass
    finally:
        try:
            writer.close()
        except OSError:
            pass


async def handle_proxy_client(
    client_reader: asyncio.StreamReader,
    client_writer: asyncio.StreamWriter,
    policy: EgressPolicy,
) -> None:
    remote_writer: asyncio.StreamWriter | None = None
    try:
        raw_head = await asyncio.wait_for(client_reader.readuntil(b"\r\n\r\n"), timeout=10.0)
        lines = raw_head.decode("latin-1").split("\r\n")
        request_line = lines[0].split(" ", 2)
        if len(request_line) != 3:
            client_writer.write(b"HTTP/1.1 400 Bad Request\r\n\r\n")
            await client_writer.drain()
            return
        method, target, _ = request_line
        if method == "CONNECT":
            host = target.split(":", 1)[0]
            decision = policy.validate_destination(f"https://{host}/", require_https=True)
            remote_reader, upstream_writer = await asyncio.wait_for(
                asyncio.open_connection(decision.pinned_ip, decision.port), timeout=10.0
            )
            remote_writer = upstream_writer
            client_writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            await client_writer.drain()
            await asyncio.gather(
                _relay(client_reader, upstream_writer),
                _relay(remote_reader, client_writer),
            )
        elif method in {"GET", "HEAD"}:
            # Absolute-form GET/HEAD is the plain-HTTP proxy form. An https
            # target sent this way would put plaintext on a TLS port, so
            # reject it here; HTTPS clients must use CONNECT instead.
            if not target.lower().startswith("http://"):
                client_writer.write(b"HTTP/1.1 400 Bad Request\r\n\r\n")
                await client_writer.drain()
                return
            decision = policy.validate_destination(target)
            remote_reader, upstream_writer = await asyncio.wait_for(
                asyncio.open_connection(decision.pinned_ip, decision.port), timeout=10.0
            )
            remote_writer = upstream_writer
            upstream_writer.write(raw_head)
            await upstream_writer.drain()
            await _relay(remote_reader, client_writer)
        else:
            client_writer.write(b"HTTP/1.1 405 Method Not Allowed\r\n\r\n")
            await client_writer.drain()
    except EgressBlockedError:
        client_writer.write(b"HTTP/1.1 403 Forbidden\r\n\r\n")
        await client_writer.drain()
    except (asyncio.TimeoutError, OSError, ValueError):
        try:
            client_writer.write(b"HTTP/1.1 502 Bad Gateway\r\n\r\n")
            await client_writer.drain()
        except OSError:
            pass
    finally:
        for w in (client_writer, remote_writer):
            if w is not None:
                try:
                    w.close()
                except OSError:
                    pass


async def serve_egress_proxy(
    host: str = "0.0.0.0", port: int = 8888, policy: EgressPolicy | None = None
) -> asyncio.Server:
    active_policy = policy or EgressPolicy()
    return await asyncio.start_server(
        lambda r, w: handle_proxy_client(r, w, active_policy),
        host=host,
        port=port,
    )


if __name__ == "__main__":
    import asyncio as _asyncio
    import os

    async def _main() -> None:
        server = await serve_egress_proxy(
            host=os.getenv("MIRROR_PROXY_HOST", "0.0.0.0"),
            port=int(os.getenv("MIRROR_PROXY_PORT", "8888")),
        )
        async with server:
            await server.serve_forever()

    _asyncio.run(_main())
