"""Review a Clerk development-browser bootstrap without granting egress."""

import argparse
from collections.abc import Container
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from .policy import origin
from .url_safety import canonicalise_public_url

DEVELOPMENT_HOST_SUFFIX = ".clerk.accounts.dev"
BOOTSTRAP_PATH = "/v1/dev_browser"


def blocked_bootstrap_reason(raw_url: str, approved_origins: Container[str]) -> str | None:
    try:
        url = httpx.URL(raw_url)
        if (url.scheme == "https" and not url.userinfo and url.host.endswith(DEVELOPMENT_HOST_SUFFIX)
                and url.raw_path.partition(b"?")[0] == BOOTSTRAP_PATH.encode()
                and origin(url) in approved_origins):
            return (
                "Only GET and HEAD are allowed. The app attempted to create a Clerk development-browser identity "
                "on an approved asset origin. Development session initialization requires a separately reviewed isolated instance."
            )
    except (httpx.InvalidURL, ValueError):
        return None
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
