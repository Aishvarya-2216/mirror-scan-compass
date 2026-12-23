"""Review a Clerk development-browser bootstrap without granting egress."""

import argparse
from collections.abc import Container
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import stat
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .policy import Blocked, origin
from .url_safety import canonicalise_public_url

DEVELOPMENT_HOST_SUFFIX = ".clerk.accounts.dev"
BOOTSTRAP_PATH = "/v1/dev_browser"
MAX_CLERK_CONFIG_BYTES = 8192
MAX_CLERK_TOKEN_BYTES = 4096
ALLOWED_CLERK_QUERY_KEYS = frozenset({"__clerk_db_jwt", "_clerk_js_version", "__clerk_api_version"})
ALLOWED_BOOTSTRAP_QUERY_KEYS = frozenset({"_clerk_js_version", "__clerk_api_version"})
_VERSION_VALUE_PATTERN = re.compile(r"^[0-9A-Za-z._-]{1,32}$")
_TOKEN_PATTERN = re.compile(r"^[\x21-\x7e]{1,4096}$")
_READ_PATH_PATTERN = re.compile(r"^/v1/[A-Za-z0-9._~/-]{1,120}$")


def is_clerk_bootstrap_url(raw_url: str, approved_origins: Container[str]) -> bool:
    try:
        url = httpx.URL(raw_url)
        return bool(
            url.scheme == "https"
            and not url.userinfo
            and url.host.endswith(DEVELOPMENT_HOST_SUFFIX)
            and url.raw_path.partition(b"?")[0] == BOOTSTRAP_PATH.encode()
            and origin(url) in approved_origins
        )
    except (httpx.InvalidURL, ValueError):
        return False


def blocked_bootstrap_reason(raw_url: str, approved_origins: Container[str]) -> str | None:
    if is_clerk_bootstrap_url(raw_url, approved_origins):
        return (
            "Only GET and HEAD are allowed. The app attempted to create a Clerk development-browser identity "
            "on an approved asset origin. Development session initialization requires a separately reviewed isolated instance."
        )
    return None


class BootstrapReview(BaseModel):
    """Capabilities a future adapter would need to enforce. This record cannot activate it."""

    model_config = ConfigDict(extra="forbid")
    enabled: Literal[False]
    registered_site_origin: str
    isolated_frontend_api_origin: str
    method: Literal["POST"]
    path: Literal["/v1/dev_browser"]
    request_body: Literal["empty"]
    max_invocations_per_scan: Literal[1]
    redirects: Literal[False]
    retries: Literal[False]
    authorization_expires_at: datetime
    subsequent_credential_requests: list[str]

    def matches_fixture_request(self, *, initiating_origin: str, method: str, url: str, body: bytes | None) -> bool:
        """Match the review scope for a simulated request without authorizing live dispatch."""
        return (
            self.authorization_expires_at > datetime.now(timezone.utc)
            and initiating_origin == self.registered_site_origin
            and method == self.method
            and url == self.isolated_frontend_api_origin + self.path
            and not body
        )

    @field_validator("registered_site_origin", "isolated_frontend_api_origin")
    @classmethod
    def exact_https_origin(cls, value: str) -> str:
        parsed = canonicalise_public_url(value, require_https=True)
        if parsed.origin != value:
            raise ValueError("Use an exact canonical HTTPS origin without a path, query, fragment or wildcard.")
        return value

    @model_validator(mode="after")
    def isolated_review(self) -> "BootstrapReview":
        if (self.registered_site_origin == self.isolated_frontend_api_origin
                or not httpx.URL(self.isolated_frontend_api_origin).host.endswith(DEVELOPMENT_HOST_SUFFIX)):
            raise ValueError("Provide a separate, exact Clerk development Frontend API origin.")
        if self.authorization_expires_at.tzinfo is None or self.authorization_expires_at <= datetime.now(timezone.utc):
            raise ValueError("Provide a future UTC review expiry.")
        if self.subsequent_credential_requests:
            raise ValueError("Follow-up credential requests need their own review.")
        return self


class AuthorizedClerkBootstrap(BaseModel):
    """Explicit operator authorization for one isolated Clerk Development bootstrap.

    Unlike :class:`BootstrapReview` (which validates disabled review records),
    this model is loaded strictly from a private mode-0600 operator file during
    an ownership-verified ``authenticated`` scan. It can never enable general
    POST traffic or non-development Clerk instances.
    """

    model_config = ConfigDict(extra="forbid")
    enabled: Literal[True]
    registered_site_origin: str
    isolated_frontend_api_origin: str
    method: Literal["POST"] = "POST"
    path: Literal["/v1/dev_browser"] = "/v1/dev_browser"
    request_body: Literal["empty"] = "empty"
    max_invocations_per_scan: Literal[1] = 1
    redirects: Literal[False] = False
    retries: Literal[False] = False
    authorization_expires_at: datetime
    allowed_followup_get_paths: list[str] = Field(default_factory=lambda: ["/v1/client"], max_length=8)

    @field_validator("registered_site_origin", "isolated_frontend_api_origin")
    @classmethod
    def exact_https_origin(cls, value: str) -> str:
        parsed = canonicalise_public_url(value, require_https=True)
        if parsed.origin != value:
            raise ValueError("Use an exact canonical HTTPS origin without a path, query, fragment or wildcard.")
        return value

    @field_validator("allowed_followup_get_paths")
    @classmethod
    def exact_read_paths(cls, values: list[str]) -> list[str]:
        for path in values:
            if not _READ_PATH_PATTERN.fullmatch(path) or ".." in path or path == BOOTSTRAP_PATH:
                raise ValueError("Only exact canonical /v1/ read paths are permitted.")
        return values

    @model_validator(mode="after")
    def validate_scope(self) -> "AuthorizedClerkBootstrap":
        if (
            self.registered_site_origin == self.isolated_frontend_api_origin
            or not httpx.URL(self.isolated_frontend_api_origin).host.endswith(DEVELOPMENT_HOST_SUFFIX)
        ):
            raise ValueError("Provide a separate, exact Clerk development Frontend API origin.")
        if self.authorization_expires_at.tzinfo is None:
            raise ValueError("Provide a UTC-aware expiry.")
        remaining = (self.authorization_expires_at - datetime.now(timezone.utc)).total_seconds()
        if not 0 < remaining <= 3600:
            raise ValueError("Clerk bootstrap authorization must expire within one hour.")
        return self


class ClerkBootstrapState:
    """In-memory single-use state for one isolated Clerk Development bootstrap."""

    def __init__(self, config: AuthorizedClerkBootstrap) -> None:
        self.config = config
        self.allowed_followup_get_paths = frozenset(config.allowed_followup_get_paths)
        self._invocations = 0
        self._db_jwt: str | None = None

    @property
    def invocations(self) -> int:
        return self._invocations

    @property
    def has_token(self) -> bool:
        return self._db_jwt is not None

    def _active(self) -> bool:
        return self.config.authorization_expires_at > datetime.now(timezone.utc)

    def can_bootstrap(
        self, *, initiating_origin: str, method: str, raw_url: str, body_empty: bool
    ) -> bool:
        if (
            not self._active()
            or self._invocations >= self.config.max_invocations_per_scan
            or initiating_origin != self.config.registered_site_origin
            or method != self.config.method
            or not body_empty
        ):
            return False
        try:
            parsed = httpx.URL(raw_url)
        except (httpx.InvalidURL, ValueError):
            return False
        if (
            parsed.userinfo
            or parsed.fragment
            or origin(parsed) != self.config.isolated_frontend_api_origin
            or parsed.path != self.config.path
        ):
            return False
        seen_keys: set[str] = set()
        for key, value in parsed.params.multi_items():
            if (
                key not in ALLOWED_BOOTSTRAP_QUERY_KEYS
                or key in seen_keys
                or not _VERSION_VALUE_PATTERN.fullmatch(value)
            ):
                return False
            seen_keys.add(key)
        return True

    def consume_bootstrap(self) -> None:
        """Reserve the single allowed bootstrap call before network dispatch."""
        if self._invocations >= self.config.max_invocations_per_scan:
            raise Blocked("Clerk development-browser bootstrap may only run once per scan.")
        self._invocations += 1

    def record_response(self, headers: httpx.Headers, body: bytes) -> None:
        """Capture only the ephemeral dev_browser identity in memory; never log it."""
        candidate = headers.get("clerk-db-jwt")
        if not candidate and body:
            try:
                payload = json.loads(body)
                if isinstance(payload, dict) and isinstance(payload.get("id"), str):
                    candidate = payload["id"]
            except ValueError:
                candidate = None
        if candidate and len(candidate) <= MAX_CLERK_TOKEN_BYTES and _TOKEN_PATTERN.fullmatch(candidate):
            self._db_jwt = candidate

    def allows_followup_get(
        self, *, initiating_origin: str, method: str, url: httpx.URL
    ) -> bool:
        if (
            not self._active()
            or self._invocations != 1
            or self._db_jwt is None
            or method != "GET"
            or initiating_origin != self.config.registered_site_origin
            or origin(url) != self.config.isolated_frontend_api_origin
            or url.path not in self.allowed_followup_get_paths
        ):
            return False
        for key, value in url.params.multi_items():
            if key not in ALLOWED_CLERK_QUERY_KEYS:
                return False
            if key == "__clerk_db_jwt" and value != self._db_jwt:
                return False
        return True


def load_clerk_bootstrap(
    directory: Path,
    site_id: str,
    target_origin: str,
    *,
    dependency_origins: Container[str],
) -> ClerkBootstrapState | None:
    """Load an optional private mode-0600 Clerk bootstrap file; fail closed on invalid files."""
    if not re.fullmatch(r"[a-f0-9]{32}", site_id):
        raise Blocked("Invalid site identifier for Clerk bootstrap configuration.")
    path = directory / f"{site_id}.clerk.json"
    if not path.exists() and not path.is_symlink():
        return None
    failure = "A valid private Clerk development bootstrap authorization for this exact site and dependency origin is required."
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(descriptor, "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_size > MAX_CLERK_CONFIG_BYTES:
                raise ValueError
            raw = stream.read(MAX_CLERK_CONFIG_BYTES + 1)
        if len(raw) > MAX_CLERK_CONFIG_BYTES:
            raise ValueError
        config = AuthorizedClerkBootstrap.model_validate_json(raw)
        if (
            config.registered_site_origin != target_origin
            or config.isolated_frontend_api_origin not in dependency_origins
        ):
            raise ValueError
    except (OSError, ValueError, httpx.InvalidURL):
        raise Blocked(failure) from None
    return ClerkBootstrapState(config)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("review_file", type=Path)
    args = parser.parse_args()
    try:
        with args.review_file.open("rb") as stream:
            data = stream.read(8193)
        if len(data) > 8192:
            raise ValueError
        BootstrapReview.model_validate_json(data)
    except (OSError, ValueError):
        # This CLI never prints the input, which could contain credentials by mistake.
        parser.error("The review must contain exact isolated HTTPS origins, a future expiry, and disabled activation.")
    print("Review record validated. Network activation remains disabled.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
