"""Private, first-party HTTP session state for a bounded browser scan."""

from datetime import datetime, timezone
from pathlib import Path
import os
import re
import stat
from typing import Annotated, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field

from .clerk_bootstrap import ClerkBootstrapState
from .policy import Blocked, origin

BrowserMode = Literal["passive", "real_browser", "authenticated"]
MAX_SESSION_BYTES = 16_384
MAX_SESSION_COOKIES = 24
COOKIE_NAME = r"^[!#$%&'*+.\x60|~_0-9A-Za-z^-]+$"
COOKIE_VALUE = r"^[\x21\x23-\x2b\x2d-\x3a\x3c-\x5b\x5d-\x7e]+$"


class TestCookie(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=128, pattern=COOKIE_NAME)
    value: str = Field(max_length=4096, pattern=COOKIE_VALUE, repr=False)
    path: str = Field(default="/", pattern=r"^/[^\s;?#]*$", max_length=256)


class TestSession(BaseModel):
    model_config = ConfigDict(extra="forbid")
    origin: str
    expires_at: datetime
    reviewed_requests: list[Annotated[str, Field(pattern=r"^/[^\s#]*$", max_length=1024)]] = Field(min_length=1, max_length=120)
    cookies: list[TestCookie] = Field(min_length=1, max_length=MAX_SESSION_COOKIES)


class BrowserState:
    def __init__(
        self,
        target_origin: str,
        configuration: TestSession | None = None,
        *,
        clerk_bootstrap: ClerkBootstrapState | None = None,
    ) -> None:
        self.origin = target_origin
        self.cookies = httpx.Cookies()
        self.expires_at = configuration.expires_at if configuration else None
        self.reviewed_requests = frozenset(configuration.reviewed_requests) if configuration else None
        self.clerk_bootstrap = clerk_bootstrap
        if configuration:
            for cookie in configuration.cookies:
                self.cookies.set(cookie.name, cookie.value, domain=httpx.URL(target_origin).host, path=cookie.path)

    def cookie_header(self, url: httpx.URL) -> str | None:
        if origin(url) != self.origin:
            return None
        if self.expires_at and datetime.now(timezone.utc) >= self.expires_at:
            raise Blocked("The approved test session expired.")
        if self.reviewed_requests is not None and url.raw_path.decode("ascii") not in self.reviewed_requests:
            raise Blocked("The request is outside the operator-reviewed test session paths.")
        request = httpx.Request("GET", url)
        self.cookies.set_cookie_header(request)
        header = request.headers.get("cookie")
        if header and len(header) > MAX_SESSION_BYTES:
            raise Blocked("First-party session cookies exceed the scan limit.")
        return header

    def receive(self, url: httpx.URL, response: httpx.Response) -> None:
        if origin(url) != self.origin:
            return
        values = response.headers.get_list("set-cookie")
        if not values:
            return
        if len(values) > MAX_SESSION_COOKIES or sum(map(len, values)) > MAX_SESSION_BYTES:
            raise Blocked("First-party session cookies exceed the scan limit.")
        canonical = httpx.Response(response.status_code, headers=[("set-cookie", value) for value in values],
                                   request=httpx.Request("GET", url))
        self.cookies.extract_cookies(canonical)
        for cookie in list(self.cookies.jar):
            if cookie.domain.lstrip(".") != url.host:
                self.cookies.jar.clear(cookie.domain, cookie.path, cookie.name)
        if len(self.cookies.jar) > MAX_SESSION_COOKIES:
            self.cookies.clear()
            raise Blocked("First-party session cookies exceed the scan limit.")


def load_test_session(directory: Path, site_id: str, target_origin: str) -> BrowserState:
    failure = "A current operator-provisioned test session for this exact site is required."
    if not re.fullmatch(r"[a-f0-9]{32}", site_id):
        raise Blocked(failure)
    # This platform cannot enforce the symlink-following protection
    # (os.O_NOFOLLOW) and owner-only permission bits that operator session
    # files require. Fail closed rather than silently weakening the model.
    if not hasattr(os, "O_NOFOLLOW"):
        raise Blocked("Session-file security is not supported on this platform.")
    try:
        descriptor = os.open(directory / f"{site_id}.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(descriptor, "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_size > MAX_SESSION_BYTES:
                raise ValueError
            raw = stream.read(MAX_SESSION_BYTES + 1)
        if len(raw) > MAX_SESSION_BYTES:
            raise ValueError
        profile = TestSession.model_validate_json(raw)
        if (profile.origin != target_origin or profile.expires_at.tzinfo is None
                or not 0 < (profile.expires_at - datetime.now(timezone.utc)).total_seconds() <= 3600):
            raise ValueError
        for path in profile.reviewed_requests:
            if path.startswith("//") or httpx.URL(target_origin + path).raw_path.decode("ascii") != path:
                raise ValueError
    except (OSError, ValueError, httpx.InvalidURL):
        raise Blocked(failure) from None
    return BrowserState(target_origin, profile)
