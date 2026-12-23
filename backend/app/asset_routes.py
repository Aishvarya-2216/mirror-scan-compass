"""Chromium request interception for browser-validated dependency redirects."""

import base64
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import httpx
from playwright.async_api import CDPSession


def request_key(url: httpx.URL) -> str:
    """Match the URL Chromium requests without a fragment or implicit slash."""
    return str(url.copy_with(raw_path=url.raw_path, fragment=None))


@dataclass(frozen=True)
class RedirectHop:
    destination: str
    resource_type: str
    visited: frozenset[str]


class DependencyRedirect(Exception):
    def __init__(self, status: int, headers: dict[str, str], hop: RedirectHop):
        self.status = status
        self.headers = headers
        self.hop = hop


@dataclass(frozen=True)
class ChromiumRequest:
    url: str
    method: str
    resource_type: str
    headers: dict[str, str]
    has_post_data: bool = False


class ChromiumRoute:
    def __init__(
        self,
        session: CDPSession,
        request_id: str,
        request: ChromiumRequest,
        pending: dict[str, RedirectHop],
        visited: frozenset[str],
    ):
        self.session = session
        self.request_id = request_id
        self.request = request
        self.pending = pending
        self.visited = visited

    async def fulfill(self, *, status: int, headers: dict[str, str], body: bytes) -> None:
        await self.session.send("Fetch.fulfillRequest", {
            "requestId": self.request_id,
            "responseCode": status,
            "responseHeaders": [{"name": name, "value": value} for name, value in headers.items()],
            "body": base64.b64encode(body).decode("ascii"),
        })

    async def abort(self, error_code: str) -> None:
        await self.session.send("Fetch.failRequest", {
            "requestId": self.request_id,
            "errorReason": "BlockedByClient" if error_code == "blockedbyclient" else "Failed",
        })

    async def redirect(self, redirect: DependencyRedirect) -> None:
        # Register the exact next request before Chromium sees the Location.
        self.pending[self.request_id] = redirect.hop
        await self.fulfill(status=redirect.status, headers=redirect.headers, body=b"")


async def intercept_chromium(
    session: CDPSession, handle: Callable[[ChromiumRoute], Awaitable[None]],
) -> None:
    """Pause every hop. Playwright routing only handles the initial request."""
    pending: dict[str, RedirectHop] = {}

    async def on_request(event: dict[str, Any]) -> None:
        item = event["request"]
        request = ChromiumRequest(
            url=item["url"], method=item["method"], resource_type=event["resourceType"].lower(),
            headers={name.lower(): value for name, value in item["headers"].items()},
            has_post_data=bool(item.get("hasPostData") or item.get("postData")),
        )
        previous_id = event.get("redirectedRequestId")
        hop = pending.pop(previous_id, None) if previous_id else None
        route = ChromiumRoute(
            session, event["requestId"], request, pending,
            hop.visited if hop is not None else frozenset(),
        )
        if previous_id and (
            hop is None or request.url != hop.destination or request.resource_type != hop.resource_type
            or request.method not in {"GET", "HEAD"}
        ):
            await route.abort("blockedbyclient")
            return
        await handle(route)

    session.on("Fetch.requestPaused", on_request)
    await session.send("Network.setCacheDisabled", {"cacheDisabled": True})
    await session.send("Fetch.enable", {"patterns": [{"urlPattern": "*", "requestStage": "Request"}]})
