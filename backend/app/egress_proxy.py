"""Policy-enforcing outbound egress validator and DNS-pinned connection guard."""

from __future__ import annotations

import ipaddress
import socket
from dataclasses import dataclass
from typing import Callable

from .url_safety import UnsafeUrlError, canonicalise_public_url, is_public_ip


class EgressBlockedError(PermissionError):
    """Raised when an outbound connection violates MIRROR's egress policy."""


@dataclass(frozen=True, slots=True)
class EgressDecision:
    host: str
    port: int
    pinned_ip: str


def default_dns_resolver(host: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    ips: list[str] = []
    for info in infos:
        sockaddr = info[4]
        if sockaddr:
            ips.append(str(sockaddr[0]))
    return ips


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

        assert pinned is not None
        return EgressDecision(host=canonical.host, port=port, pinned_ip=pinned)

    def validate_redirect(
        self, location: str, *, require_https: bool = False
    ) -> EgressDecision:
        return self.validate_destination(location, require_https=require_https)
