"""Unit tests for the general auth SDK origin recognition.

These tests verify the mechanism that auto-approves authentication provider
SDK CDNs as read-only dependencies, without hardcoding per-site origins.
"""

from __future__ import annotations

import pytest

from app.network import (
    is_auth_sdk_blocked_path,
    is_auth_sdk_origin,
)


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
