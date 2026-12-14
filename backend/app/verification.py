"""Ownership verification challenges (DNS TXT and .well-known file)."""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable, Literal

VerificationMethod = Literal["dns_txt", "well_known"]
TXT_PREFIX = "mirror-verify="
WELL_KNOWN_PATH = "/.well-known/mirror-verification.txt"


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


def verify_challenge(
    challenge: OwnershipChallenge,
    *,
    dns_lookup: Callable[[str], list[str]] | None = None,
    http_fetch: Callable[[str], str | None] | None = None,
    now: datetime | None = None,
) -> tuple[bool, str]:
    """Verify ownership challenge using injected DNS TXT or HTTPS .well-known fetcher."""
    current = now or datetime.now(timezone.utc)
    if current >= challenge.expires_at:
        return False, "Verification challenge has expired."

    if challenge.method == "dns_txt":
        if dns_lookup is None:
            return False, "DNS TXT verification resolver is unavailable."
        records = dns_lookup(challenge.dns_name)
        if any(record.strip() == challenge.expected_record for record in records):
            return True, "DNS TXT record verified."
        return False, f"Expected TXT record '{challenge.expected_record}' at {challenge.dns_name}."

    if challenge.method == "well_known":
        if http_fetch is None:
            return False, "HTTPS verification fetcher is unavailable."
        body = http_fetch(challenge.well_known_url)
        if body is not None and any(
            line.strip() == challenge.expected_record for line in body.splitlines()
        ):
            return True, "Well-known verification file verified."
        return (
            False,
            f"Expected '{challenge.expected_record}' at {challenge.well_known_url}.",
        )

    return False, "Unsupported verification method."
