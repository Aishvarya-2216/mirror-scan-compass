"""Policy-enforcing outbound egress validator and DNS-pinned connection guard."""

from __future__ import annotations

import asyncio
import hmac
import ipaddress
import os
import socket
import sys
from time import time
from dataclasses import dataclass
from typing import Callable

import httpx

from .url_safety import UnsafeUrlError, canonicalise_public_url, is_public_ip


DNS_ORIGIN = "https://dns.google"
PROXY_LIFETIME_SECONDS = 30
MAX_PROXY_BYTES = 9 * 1024 * 1024
MAX_PROXY_CONNECTIONS = 24


def scoped_proxy(url: str, origin: str, pin: str = "-") -> httpx.Proxy:
    """Authenticate a short-lived, exact-origin grant to the internal proxy."""
    key = os.environ.get("MIRROR_SERVICE_TOKEN", "")
    if not key:
        raise ValueError("Dynamic egress requires the private service token.")
    expiry = int(time()) + PROXY_LIFETIME_SECONDS
    signature = _proxy_signature(key, origin, pin, expiry)
    return httpx.Proxy(url, headers={"Proxy-Authorization": f"Mirror {pin} {expiry} {signature}"})


def _proxy_signature(key: str, origin: str, pin: str, expiry: int) -> str:
    message = f"mirror-egress-v1 {origin} {pin} {expiry}".encode()
    return hmac.digest(key.encode(), message, "sha256").hex()


def _authorized_pin(key: str, authority: str, authorization: str) -> tuple[str, int]:
    try:
        scheme, pin, expiry_text, signature = authorization.split()
        expiry = int(expiry_text)
        if (
            not key or scheme != "Mirror" or not signature.isascii()
            or not time() < expiry <= time() + PROXY_LIFETIME_SECONDS
            or not hmac.compare_digest(signature, _proxy_signature(key, authority, pin, expiry))
        ):
            raise ValueError
        if pin == "-" and authority == DNS_ORIGIN:
            return "-", expiry
        address = ipaddress.IPv4Address(pin)
        if not is_public_ip(address):
            raise ValueError
        return str(address), expiry
    except ValueError as exc:
        raise EgressBlockedError("Invalid or expired proxy authorization.") from exc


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
            proxy=scoped_proxy(proxy_url, DNS_ORIGIN) if proxy_url else None,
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
    sent = 0
    while chunk := await reader.read(16384):
        sent += len(chunk)
        if sent > MAX_PROXY_BYTES:
            return
        writer.write(chunk)
        await writer.drain()


async def _until_either(*transfers: asyncio.Task) -> None:
    """Close both halves when transfer, peer disconnect, or cancellation wins."""
    try:
        await asyncio.wait(transfers, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in transfers:
            task.cancel()
        await asyncio.gather(*transfers, return_exceptions=True)


async def handle_proxy_client(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    policy: EgressPolicy,
    key: str,
) -> None:
    upstream_writer: asyncio.StreamWriter | None = None
    established = False
    try:
        async with asyncio.timeout(PROXY_LIFETIME_SECONDS) as connection_deadline:
            raw_head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 5)
            line, *header_lines, _, _ = raw_head.decode("ascii").split("\r\n")
            method, target, version = line.split(" ")
            if version != "HTTP/1.1":
                raise ValueError("Invalid HTTP version.")
            headers: dict[str, str] = {}
            for line in header_lines:
                name, value = line.split(":", 1)
                if name.lower() in headers:
                    raise ValueError("Duplicate proxy request header.")
                headers[name.lower()] = value.strip()

            if method == "CONNECT":
                host, port = target.split(":")
                if port != "443":
                    raise EgressBlockedError("Only HTTPS tunnels on port 443 are allowed.")
                canonical = canonicalise_public_url(f"https://{host}/", require_https=True)
                if target != f"{canonical.host}:443":
                    raise ValueError("Invalid tunnel authority.")
            elif method in {"GET", "HEAD"}:
                canonical = canonicalise_public_url(target)
                if canonical.scheme != "http" or httpx.URL(target).fragment:
                    raise ValueError("Invalid HTTP proxy target.")
            else:
                raise EgressBlockedError("Method denied by proxy policy.")

            pin, expires = _authorized_pin(key, canonical.origin, headers.get("proxy-authorization", ""))
            # A connection admitted near expiry must not extend the signed grant.
            connection_deadline.reschedule(asyncio.get_running_loop().time() + max(0, expires - time()))
            if pin == "-":
                decision = await asyncio.to_thread(policy.validate_destination, DNS_ORIGIN)
                if decision.pinned_ipv4 is None:
                    raise EgressBlockedError("No public IPv4 address for DNS resolver.")
                pin = decision.pinned_ipv4
            port_number = 443 if method == "CONNECT" else 80
            upstream, remote = await asyncio.wait_for(
                asyncio.open_connection(pin, port_number), 5
            )
            upstream_writer = remote
            established = True
            if method == "CONNECT":
                writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                await writer.drain()
                await _until_either(
                    asyncio.create_task(_relay(reader, remote)),
                    asyncio.create_task(_relay(upstream, writer)),
                )
            else:
                # Build origin-form GET/HEAD. Proxy authorization and arbitrary
                # client headers must never reach the public origin.
                path = httpx.URL(canonical.url).raw_path
                remote.write(
                    method.encode() + b" " + path + b" HTTP/1.1\r\nHost: "
                    + canonical.host.encode()
                    + b"\r\nAccept-Encoding: identity\r\nConnection: close\r\n\r\n"
                )
                await remote.drain()
                # This branch accepts one bodyless request. Stop using the
                # upstream socket as soon as the scanner closes its client.
                await _until_either(
                    asyncio.create_task(reader.read(1)),
                    asyncio.create_task(_relay(upstream, writer)),
                )
    except asyncio.IncompleteReadError:
        pass  # TCP health probe or disconnected client.
    except (EgressBlockedError, TimeoutError, OSError, ValueError, asyncio.LimitOverrunError) as exc:
        if not established:
            status = (
                b"403 Forbidden" if isinstance(exc, EgressBlockedError)
                else b"400 Bad Request" if isinstance(exc, (ValueError, asyncio.LimitOverrunError))
                else b"502 Bad Gateway"
            )
            writer.write(b"HTTP/1.1 " + status + b"\r\nConnection: close\r\nContent-Length: 0\r\n\r\n")
    finally:
        writer.close()
        if upstream_writer is not None:
            upstream_writer.close()


async def proxy_rejects_unsigned_request(host: str, port: int) -> bool:
    """Check default denial and the HTTP protocol without doing a DNS lookup."""
    try:
        async with asyncio.timeout(1):
            reader, writer = await asyncio.open_connection(host, port)
            try:
                writer.write(b"CONNECT health.example:443 HTTP/1.1\r\nHost: health.example:443\r\n\r\n")
                await writer.drain()
                return (await reader.readline()).startswith(b"HTTP/1.1 403 ")
            finally:
                writer.close()
                await writer.wait_closed()
    except (OSError, TimeoutError, ValueError):
        return False


async def serve_egress_proxy(
    host: str = "0.0.0.0",
    port: int = 8888,
    policy: EgressPolicy | None = None,
    *,
    key: str = "",
) -> asyncio.Server:
    active_policy = policy or EgressPolicy()
    active = 0

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        nonlocal active
        if active >= MAX_PROXY_CONNECTIONS:
            try:
                writer.write(
                    b"HTTP/1.1 503 Service Unavailable\r\n"
                    b"Connection: close\r\nContent-Length: 0\r\n\r\n"
                )
                await writer.drain()
            except OSError:
                pass
            writer.close()
            return
        active += 1
        try:
            await handle_proxy_client(reader, writer, active_policy, key)
        finally:
            active -= 1

    return await asyncio.start_server(handle, host=host, port=port, limit=8192)


if __name__ == "__main__":
    async def _main() -> None:
        key = os.environ["MIRROR_SERVICE_TOKEN"]
        if not key:
            raise ValueError("Egress proxy requires the private service token.")
        server = await serve_egress_proxy(key=key)
        async with server:
            await server.serve_forever()

    if sys.argv[1:] == ["--check"]:
        raise SystemExit(0 if asyncio.run(proxy_rejects_unsigned_request("127.0.0.1", 8888)) else 1)
    asyncio.run(_main())
