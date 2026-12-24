"""Unit tests for the general auth SDK origin recognition and approval.

These tests verify that auth provider SDK CDNs are recognised by host pattern
but are NEVER auto-approved: they must be listed explicitly as dependencies and
still resolve to a public IPv4 address. Auth state-changing paths are always
blocked, and the main target must match its registered origin exactly.
"""

from __future__ import annotations

import httpx
import pytest

from app.network import (
    is_auth_sdk_blocked_path,
    is_auth_sdk_origin,
)
from app.policy import Blocked, Policy

PUBLIC_IP = "93.184.216.34"


def _policy() -> Policy:
    # Deterministic public address so egress validation succeeds offline.
    return Policy(frozenset(), None, resolver=lambda *_: [PUBLIC_IP])


def _auth_sdk_url(path: str) -> httpx.URL:
    return httpx.URL(f"https://cdn.clerk.com{path}")


@pytest.mark.parametrize(
    "origin",
    [
        "https://cdn.clerk.com",
        "https://cdn.auth0.com",
        "https://www.gstatic.com",
        "https://project123.supabase.co",
    ],
)
def test_auth_sdk_origins_are_recognized(origin: str):
    """Known auth provider SDK origins are recognized by host pattern."""
    assert is_auth_sdk_origin(origin)


@pytest.mark.parametrize(
    "origin",
    [
        "https://cdn.evil.example",
        "https://accounts.google.com",
        "https://evil.clerk.com",
        "https://clerk.com",
        "https://cdn.clerk.com.evil.example",
    ],
)
def test_non_auth_origins_are_not_recognized(origin: str):
    """Non-auth origins are not auto-approved."""
    assert not is_auth_sdk_origin(origin)


@pytest.mark.parametrize(
    "path",
    [
        "/oauth/token",
        "/oauth/authorize",
        "/mfa",
        "/mfa/challenge",
        "/multifactor",
        "/verify",
        "/signin",
        "/login",
        "/logout",
        "/session",
        "/token",
    ],
)
def test_auth_sdk_blocked_paths_are_detected(path: str):
    """Auth state-change paths are always blocked even for approved origins."""
    assert is_auth_sdk_blocked_path(path)


@pytest.mark.parametrize(
    "path",
    [
        "/clerk.js",
        "/_clerk/...",
        "/authjs/...",
        "/firebasejs/...",
        "/supabasejs/...",
        "/static/js/app.js",
        "/api/session-check",
    ],
)
def test_auth_sdk_readonly_paths_are_allowed(path: str):
    """Read-only SDK loading paths are allowed."""
    assert not is_auth_sdk_blocked_path(path)


@pytest.mark.anyio
async def test_auth_sdk_cdn_is_not_auto_approved_as_main_target():
    """An SDK CDN outside the registered origin must not be auto-approved."""
    policy = _policy()
    with pytest.raises(Blocked, match="outside the registered origin"):
        await policy.approve_dynamic(
            _auth_sdk_url("/clerk.js"),
            registered_host="site.example",
            registered_origin="https://site.example",
        )


@pytest.mark.anyio
async def test_auth_sdk_cdn_approved_only_as_explicit_dependency():
    """An SDK CDN is approved only when explicitly listed as a dependency."""
    policy = _policy()
    targets = await policy.approve_dependencies((_auth_sdk_url("/clerk.js"),))
    assert len(targets) == 1
    assert str(targets[0].address) == PUBLIC_IP


@pytest.mark.anyio
async def test_auth_sdk_state_changing_path_rejected_even_when_approved():
    """Token/session paths are blocked even for an explicitly approved origin."""
    policy = _policy()
    with pytest.raises(Blocked, match="state-changing"):
        await policy.approve_dynamic(
            _auth_sdk_url("/oauth/token"),
            registered_host="cdn.clerk.com",
            registered_origin="https://cdn.clerk.com",
        )


@pytest.mark.anyio
async def test_main_target_must_match_registered_origin_exactly():
    """The scanned target must equal the registered origin; no host widening."""
    policy = _policy()
    with pytest.raises(Blocked, match="outside the registered origin"):
        await policy.approve_dynamic(
            httpx.URL("https://evil.example/secret"),
            registered_host="site.example",
            registered_origin="https://site.example",
        )
