"""Approve an exact origin before DNS, then pin one safe address for the scan."""

import asyncio
import ipaddress
import os
import re
import socket
from collections.abc import Callable
from dataclasses import dataclass

import httpx

from .egress_proxy import EgressBlockedError, EgressPolicy, default_dns_resolver
from .models import MAX_URL_LENGTH
from .url_safety import UnsafeUrlError, canonicalise_public_url

MAX_DEPENDENCY_ORIGINS = 5
ORIGIN_PATTERN = r"(?ai)https?://[a-z0-9.-]+(?::[0-9]{1,5})?"
# Azure's platform services use this address even though it looks public.
AZURE_PLATFORM_IP = ipaddress.IPv4Address("168.63.129.16")


class Blocked(Exception):
    """A target or request was refused by the scanner's policy."""


def parse_url(raw: str) -> httpx.URL:
    # Check the original authority before a URL parser can normalize credentials,
    # control characters or ambiguous host syntax. IPv6 literals are out of scope.
    if (
        len(raw) > MAX_URL_LENGTH
        or not re.match(ORIGIN_PATTERN + r"(?:[/?#]|$)", raw)
        or re.search(r"[\x00-\x20\x7f\\]", raw)
    ):
        raise ValueError("Expected an HTTP(S) URL without credentials.")
    try:
        url = httpx.URL(raw)
    except httpx.InvalidURL as exc:
        raise ValueError("Invalid URL.") from exc
    if len(url.raw_host) > 253 or any(
        not 1 <= len(label) <= 63 or label.startswith(b"-") or label.endswith(b"-")
        for label in url.raw_host.split(b".")
    ):
        raise ValueError("Invalid hostname.")
    if url.port == 0 or (url.port and url.port > 65535):
        raise ValueError("Invalid port.")
    return url


def origin(url: httpx.URL) -> str:
    return f"{url.scheme}://{url.netloc.decode('ascii')}"


def parse_dependency_origins(entries: list[str], registered_origin: str) -> tuple[httpx.URL, ...]:
    """Validate the entire explicit allowlist before any DNS lookups."""
    origins: dict[str, httpx.URL] = {}
    for entry in entries:
        if not re.fullmatch(r"(?ai)https://[a-z0-9.-]+(?::443)?/?", entry):
            raise ValueError("Dependencies require exact public HTTPS origins without paths or queries.")
        try:
            canonical = canonicalise_public_url(entry, require_https=True)
        except UnsafeUrlError as exc:
            raise ValueError("Dependencies require exact public HTTPS origins.") from exc
        if canonical.origin == registered_origin:
            raise ValueError("The registered website is already in scope.")
        origins[canonical.origin] = httpx.URL(canonical.url)
    return tuple(origins.values())


@dataclass(frozen=True)
class Target:
    url: httpx.URL
    address: ipaddress.IPv4Address

    def check_request(self, raw: str) -> httpx.URL:
        try:
            url = parse_url(raw)
        except ValueError as exc:
            raise Blocked("Invalid request URL.") from exc
        if origin(url) != origin(self.url):
            raise Blocked("Cross-origin request blocked.")
        return url


@dataclass(frozen=True)
class Policy:
    allowed_origins: frozenset[str]
    fixture_origin: str | None
    # DNS resolver seam for tests. Production always uses the system resolver
    # via `default_dns_resolver`; the static allowlist above never applies to
    # dynamic registrations (see `approve_dynamic`).
    resolver: Callable[[str, int], list[str]] | None = None

    @classmethod
    def from_env(cls) -> "Policy":
        allowed = set()
        for entry in os.getenv("MIRROR_ALLOWED_ORIGINS", "").split(","):
            entry = entry.strip()
            if not entry:
                continue
            # Reject paths *before* URL normalization can turn /folder/.. into /.
            if not re.fullmatch(ORIGIN_PATTERN + "/?", entry):
                raise ValueError("MIRROR_ALLOWED_ORIGINS requires bare origins.")
            allowed.add(origin(parse_url(entry)))

        fixture = None
        if port := os.getenv("MIRROR_FIXTURE_PORT"):
            if not port.isdecimal() or not 1024 <= int(port) <= 65535:
                raise ValueError("MIRROR_FIXTURE_PORT must be between 1024 and 65535.")
            fixture = f"http://127.0.0.1:{int(port)}"
        return cls(frozenset(allowed), fixture)

    async def approve(self, url: httpx.URL) -> Target:
        if origin(url) == self.fixture_origin:
            return Target(url, ipaddress.IPv4Address("127.0.0.1"))
        if origin(url) not in self.allowed_origins:
            raise Blocked("Origin is not approved.")

        # Only IPv4 connections are supported. Check every A record, even if
        # the first is public. The HTTP client never resolves the name again.
        records = await asyncio.get_running_loop().getaddrinfo(
            url.raw_host.decode("ascii"),
            None,
            family=socket.AF_INET,
            type=socket.SOCK_STREAM,
        )
        addresses = [ipaddress.IPv4Address(record[4][0]) for record in records]
        if not addresses or any(
            not ip.is_global or ip.is_multicast or ip == AZURE_PLATFORM_IP
            for ip in addresses
        ):
            raise Blocked(
                "Target does not resolve exclusively to public IPv4 addresses."
            )
        return Target(url, addresses[0])

    async def approve_dependencies(self, urls: tuple[httpx.URL, ...]) -> tuple[Target, ...]:
        results = await asyncio.gather(*(
            self.approve_dynamic(url, registered_host=url.host, registered_origin=origin(url))
            for url in urls
        ), return_exceptions=True)
        approved = []
        for result in results:
            if isinstance(result, BaseException):
                raise result
            approved.append(result)
        return tuple(approved)

    async def approve_dynamic(
        self, url: httpx.URL, *, registered_host: str, registered_origin: str
    ) -> Target:
        """Authorise one scan against a dynamic registration, never the static list.

        The registered origin is the authority for this scan: the URL must
        match it exactly, and `EgressPolicy` then resolves the registered
        host once, rejecting the scan if *any* answer is non-public
        (SSRF/metadata/rebinding defence) before pinning the first public
        IPv4 address for the connection. `MIRROR_ALLOWED_ORIGINS` and the
        fixture exception deliberately do not apply here.

        Auth provider SDK CDNs are never auto-approved: they must be listed
        explicitly by the caller (which reaches this method through
        approve_dependencies) and still must resolve to a public IPv4 address.
        Auth state-changing paths (token exchange, MFA, sign-in/out, session)
        are rejected regardless of approval.
        """
        from .network import is_auth_sdk_blocked_path, is_auth_sdk_origin
        # Authentication state-changing paths are never reachable, even when the
        # origin is explicitly approved as a dependency.
        if is_auth_sdk_origin(str(origin(url))) and is_auth_sdk_blocked_path(url.path):
            raise Blocked("Authentication state-changing paths are not allowed.")
        # The registered origin is the authority for this scan: the URL must
        # match it exactly, and `EgressPolicy` then resolves the host once,
        # rejecting the scan if *any* answer is non-public (SSRF/metadata/
        # rebinding defence) before pinning the first public IPv4 address for
        # the connection. `MIRROR_ALLOWED_ORIGINS` and the fixture exception
        # deliberately do not apply here. There is no implicit SDK approval:
        # dependencies are approved only when the caller explicitly lists them
        # (via approve_dependencies), and this method never widens that list.
        if origin(url) != registered_origin:
            raise Blocked("URL is outside the registered origin.")
        egress = EgressPolicy(
            allowed_hosts=frozenset({registered_host}),
            resolver=self.resolver if self.resolver is not None else default_dns_resolver,
        )
        try:
            decision = await asyncio.to_thread(egress.validate_destination, str(url))
        except EgressBlockedError as exc:
            raise Blocked(str(exc)) from exc
        if decision.pinned_ipv4 is None:
            raise Blocked("Target does not resolve to a public IPv4 address.")
        return Target(url, ipaddress.IPv4Address(decision.pinned_ipv4))
