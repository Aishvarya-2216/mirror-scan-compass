"""Authoritative backend URL parsing, canonicalisation, and SSRF rejection."""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

AZURE_PLATFORM_IP = ipaddress.IPv4Address("168.63.129.16")
METADATA_HOSTS = frozenset(
    {
        "metadata.google.internal",
        "metadata.goog",
        "169.254.169.254",
        "168.63.129.16",
    }
)
BLOCKED_SUFFIXES = (".localhost", ".local", ".internal", ".home.arpa", ".lan")
HOSTNAME_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


class UnsafeUrlError(ValueError):
    """Raised when a submitted URL fails canonicalisation or safety policy."""


@dataclass(frozen=True, slots=True)
class CanonicalUrl:
    url: str
    scheme: str
    host: str
    origin: str
    path: str


def is_public_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Return True only for globally routable, non-metadata IP addresses."""
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if ip == AZURE_PLATFORM_IP:
        return False
    return bool(
        ip.is_global
        and not ip.is_private
        and not ip.is_loopback
        and not ip.is_link_local
        and not ip.is_multicast
        and not ip.is_reserved
        and not ip.is_unspecified
    )


def _looks_like_ip_or_ambiguous_host(host: str) -> bool:
    """Reject raw IPv4/IPv6 literals and ambiguous numeric/hex/octal host encodings."""
    cleaned = host.strip("[]")
    try:
        ipaddress.ip_address(cleaned)
        return True
    except ValueError:
        pass
    # Reject single-integer, hex (0x7f000001), or octal (0177.0.0.1) encodings.
    if host.isdigit() or host.startswith("0x"):
        return True
    parts = host.split(".")
    if all(re.fullmatch(r"(?:0x[0-9a-f]+|0[0-7]+|[0-9]+)", p) for p in parts if p):
        return True
    return False


def canonicalise_public_url(
    raw_url: str, *, require_https: bool = False
) -> CanonicalUrl:
    """Parse, validate, and canonicalise an eligible public HTTP(S) URL."""
    if not isinstance(raw_url, str):
        raise UnsafeUrlError("URL must be a string.")
    candidate = raw_url.strip()
    if not candidate or len(candidate) > 2048:
        raise UnsafeUrlError("URL must be between 1 and 2048 characters.")
    if any(ord(ch) < 32 or ord(ch) == 127 or ch.isspace() for ch in candidate):
        raise UnsafeUrlError("URL contains invalid control or whitespace characters.")

    parsed = urlsplit(candidate)
    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"}:
        raise UnsafeUrlError("Only http and https URLs are supported.")
    if require_https and scheme != "https":
        raise UnsafeUrlError("HTTPS is required for this workflow.")
    if parsed.username is not None or parsed.password is not None:
        raise UnsafeUrlError("Embedded credentials in URLs are not permitted.")
    if not parsed.hostname:
        raise UnsafeUrlError("URL must include a valid hostname.")

    try:
        port = parsed.port
    except ValueError as exc:
        raise UnsafeUrlError("URL contains an invalid port.") from exc

    if port is not None:
        if (scheme == "http" and port != 80) or (scheme == "https" and port != 443):
            raise UnsafeUrlError("Only standard ports (80 for HTTP, 443 for HTTPS) are permitted.")

    host = parsed.hostname.lower().rstrip(".")
    if not host or len(host) > 253:
        raise UnsafeUrlError("Hostname is empty or exceeds maximum length.")
    if host == "localhost" or any(host.endswith(suffix) for suffix in BLOCKED_SUFFIXES):
        raise UnsafeUrlError("Localhost and internal hostnames are not permitted.")
    if host in METADATA_HOSTS:
        raise UnsafeUrlError("Cloud metadata destinations are not permitted.")
    if _looks_like_ip_or_ambiguous_host(host):
        raise UnsafeUrlError("Direct IP addresses and ambiguous numeric hosts are not permitted.")

    labels = host.split(".")
    if len(labels) < 2 or any(not HOSTNAME_LABEL_RE.match(label) for label in labels):
        raise UnsafeUrlError("Hostname must be a valid public DNS name.")

    path = parsed.path or "/"
    origin = f"{scheme}://{host}"
    canonical = urlunsplit((scheme, host, path, parsed.query, ""))
    return CanonicalUrl(
        url=canonical,
        scheme=scheme,
        host=host,
        origin=origin,
        path=path,
    )
