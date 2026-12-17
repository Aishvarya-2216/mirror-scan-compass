"""Ownership verification challenges (DNS TXT and .well-known file).

The default resolvers are real: DNS TXT lookups go through `dnspython`
against the deployment's configured nameservers, falling back to
DNS-over-HTTPS (via the egress proxy when one is configured — the scanner
network itself has no direct route to public resolvers). The well-known
file is fetched over HTTPS to a DNS-pinned public IPv4 address with TLS SNI
for the registered host. Either path fails closed — an unavailable or
failing resolver never verifies a challenge, it returns an accurate reason
instead. Injected resolvers (tests) keep the previous contract.
"""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable, Literal

import httpx

from .egress_proxy import DNS_ORIGIN, EgressBlockedError, EgressPolicy, scoped_proxy
from .url_safety import UnsafeUrlError, canonicalise_public_url

VerificationMethod = Literal["dns_txt", "well_known"]
TXT_PREFIX = "mirror-verify="
WELL_KNOWN_PATH = "/.well-known/mirror-verification.txt"
MAX_WELL_KNOWN_BYTES = 16384


class VerificationUnavailableError(Exception):
    """The resolver itself could not run (missing library or unreachable DNS)."""


@dataclass(frozen=True, slots=True)
class OwnershipChallenge:
    website_id: str
    host: str
    method: VerificationMethod
    token: str
    expected_record: str
    dns_name: str
    well_known_url: str
    expires_at: datetime


def create_challenge(
    website_id: str,
    host: str,
    method: VerificationMethod,
    *,
    ttl_hours: int = 24,
    now: datetime | None = None,
) -> OwnershipChallenge:
    current = now or datetime.now(timezone.utc)
    token = secrets.token_urlsafe(24)
    expected = f"{TXT_PREFIX}{token}"
    return OwnershipChallenge(
        website_id=website_id,
        host=host,
        method=method,
        token=token,
        expected_record=expected,
        dns_name=f"_mirror-verification.{host}",
        well_known_url=f"https://{host}{WELL_KNOWN_PATH}",
        expires_at=current + timedelta(hours=ttl_hours),
    )


def _system_dns_txt(name: str, *, timeout: float) -> list[str]:
    """TXT lookup via the configured system nameservers (dnspython)."""
    try:
        import dns.exception
        import dns.resolver
    except ImportError as exc:  # pragma: no cover - dnspython is a hard dependency
        raise VerificationUnavailableError("DNS TXT library is not installed.") from exc

    resolver = dns.resolver.Resolver(configure=True)
    resolver.timeout = min(5.0, timeout)
    resolver.lifetime = timeout
    try:
        answer = resolver.resolve(name, "TXT")
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        return []
    except (dns.resolver.Timeout, dns.resolver.NoNameservers, dns.exception.DNSException) as exc:
        raise VerificationUnavailableError(f"DNS TXT lookup failed for '{name}'.") from exc

    records: list[str] = []
    for rdata in answer:
        joined = b"".join(rdata.strings).decode("utf-8", errors="replace")
        records.append(joined)
    return records


def _dns_over_https(
    name: str, *, timeout: float, transport: httpx.BaseTransport | None = None
) -> list[str]:
    """TXT lookup via DNS-over-HTTPS, routed through the egress proxy if set.

    The scanner runs on an internal-only network whose embedded DNS may not
    forward TXT queries, but HTTPS via the policy-enforcing egress proxy is
    the sanctioned path to public addresses. NXDOMAIN (RCODE 3) is an empty
    answer, not an error.
    """
    proxy_url = os.getenv("MIRROR_EGRESS_PROXY_URL", "").strip() or None
    try:
        with httpx.Client(
            timeout=timeout,
            follow_redirects=False,
            trust_env=False,
            proxy=scoped_proxy(proxy_url, DNS_ORIGIN) if proxy_url else None,
            transport=transport,
        ) as client:
            response = client.get(
                "https://dns.google/resolve",
                params={"name": name, "type": "TXT"},
                headers={"Accept": "application/dns-json"},
            )
    except httpx.HTTPError as exc:
        raise VerificationUnavailableError(f"DNS-over-HTTPS lookup failed for '{name}'.") from exc
    if response.status_code != 200:
        raise VerificationUnavailableError(
            f"DNS-over-HTTPS lookup for '{name}' returned HTTP {response.status_code}."
        )
    try:
        payload = response.json()
    except ValueError as exc:
        raise VerificationUnavailableError(f"Invalid DNS-over-HTTPS answer for '{name}'.") from exc
    status = payload.get("Status")
    if status == 3:  # NXDOMAIN: the name does not exist.
        return []
    if status != 0:
        raise VerificationUnavailableError(
            f"DNS-over-HTTPS lookup for '{name}' returned status {status!r}."
        )
    records: list[str] = []
    for answer in payload.get("Answer") or []:
        if answer.get("type") == 16 and isinstance(answer.get("data"), str):
            records.append(answer["data"])
    return records


def resolve_dns_txt(name: str, *, timeout: float = 10.0) -> list[str]:
    """Return the TXT strings published at `name`.

    Tries the configured system nameservers first; if they cannot answer
    (timeout, unreachable, library missing), falls back to DNS-over-HTTPS.
    A name that does not exist, or exists without TXT records, returns an
    empty list (verification then fails with the expected-record message).
    Only when neither path can complete raises `VerificationUnavailableError`.
    """
    if os.getenv("MIRROR_EGRESS_PROXY_URL", "").strip():
        return _dns_over_https(name, timeout=timeout)
    try:
        return _system_dns_txt(name, timeout=timeout / 2)
    except VerificationUnavailableError:
        return _dns_over_https(name, timeout=timeout / 2)


def fetch_well_known(
    url: str, *, timeout: float = 10.0, transport: httpx.BaseTransport | None = None
) -> str | None:
    """Fetch a verification file over HTTPS from a DNS-pinned public address.

    Returns the decoded body for an HTTP 200 response. A non-200 response
    returns `None`; transport/resolution failures raise
    `VerificationUnavailableError`. Every resolved address must be public —
    a host that resolves (even partly) to a private or metadata address is
    refused before any connection is made.
    """
    try:
        canonical = canonicalise_public_url(url, require_https=True)
    except UnsafeUrlError as exc:
        raise VerificationUnavailableError(str(exc)) from exc

    try:
        decision = EgressPolicy().validate_destination(canonical.url, require_https=True)
    except EgressBlockedError as exc:
        raise VerificationUnavailableError(str(exc)) from exc
    if decision.pinned_ipv4 is None:
        raise VerificationUnavailableError("No public IPv4 address for verification.")

    proxy_url = os.getenv("MIRROR_EGRESS_PROXY_URL", "").strip()
    request_url = httpx.URL(canonical.url)
    proxy = None
    extensions = None
    if proxy_url:
        proxy = scoped_proxy(proxy_url, canonical.origin, decision.pinned_ipv4)
    else:
        request_url = request_url.copy_with(host=decision.pinned_ipv4)
        extensions = {"sni_hostname": canonical.host}
    try:
        with httpx.Client(
            timeout=timeout, follow_redirects=False, trust_env=False,
            proxy=proxy, transport=transport,
        ) as client:
            with client.stream(
                "GET",
                request_url,
                headers={"Accept": "text/plain", "Host": canonical.host, "Accept-Encoding": "identity"},
                extensions=extensions,
            ) as response:
                if response.status_code != 200 or response.headers.get("content-encoding", "identity").lower() != "identity":
                    return None
                chunks: list[bytes] = []
                size = 0
                for chunk in response.iter_bytes():
                    size += len(chunk)
                    if size > MAX_WELL_KNOWN_BYTES:
                        return None
                    chunks.append(chunk)
    except (httpx.HTTPError, OSError) as exc:
        raise VerificationUnavailableError(
            f"Could not fetch the verification file from '{canonical.host}'."
        ) from exc
    return b"".join(chunks).decode("utf-8", errors="replace")


def _normalise_record(record: str) -> str:
    # TXT values may arrive quoted and split into multiple character-strings
    # ("mirror-verify=" "token"). The expected record contains neither
    # quotes nor spaces, so removing both reconstructs the published value.
    return record.replace('"', "").replace(" ", "").strip()


def verify_challenge(
    challenge: OwnershipChallenge,
    *,
    dns_lookup: Callable[[str], list[str]] | None = None,
    http_fetch: Callable[[str], str | None] | None = None,
    now: datetime | None = None,
) -> tuple[bool, str]:
    """Verify ownership challenge using DNS TXT or HTTPS .well-known fetch.

    With no injected resolver, the real resolvers above are used. Failures
    never verify: they return an accurate reason distinguishing a missing
    record from a resolver that could not complete the lookup.
    """
    current = now or datetime.now(timezone.utc)
    if current >= challenge.expires_at:
        return False, "Verification challenge has expired."

    if challenge.method == "dns_txt":
        try:
            records = dns_lookup(challenge.dns_name) if dns_lookup else resolve_dns_txt(
                challenge.dns_name
            )
        except VerificationUnavailableError:
            return False, "DNS TXT verification resolver is unavailable."
        except Exception:
            return (
                False,
                f"DNS TXT lookup could not be completed for '{challenge.dns_name}'.",
            )
        if any(_normalise_record(record) == challenge.expected_record for record in records):
            return True, "DNS TXT record verified."
        return False, f"Expected TXT record '{challenge.expected_record}' at {challenge.dns_name}."

    if challenge.method == "well_known":
        try:
            body = http_fetch(challenge.well_known_url) if http_fetch else fetch_well_known(
                challenge.well_known_url
            )
        except VerificationUnavailableError:
            return False, "HTTPS verification fetcher is unavailable."
        except Exception:
            return (
                False,
                f"Verification file could not be fetched from '{challenge.host}'.",
            )
        if body is not None and any(
            line.strip() == challenge.expected_record for line in body.splitlines()
        ):
            return True, "Well-known verification file verified."
        return (
            False,
            f"Expected '{challenge.expected_record}' at {challenge.well_known_url}.",
        )

    return False, "Unsupported verification method."
