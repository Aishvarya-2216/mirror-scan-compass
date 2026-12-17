"""Sensitive credential, token, and query parameter redaction for evidence."""

from __future__ import annotations

import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

SENSITIVE_QUERY_KEYS = frozenset(
    {
        "token",
        "access_token",
        "id_token",
        "refresh_token",
        "secret",
        "api_key",
        "apikey",
        "key",
        "password",
        "passwd",
        "auth",
        "session",
        "sid",
        "code",
        "access_key", "auth_token", "authorization", "client_secret", "client_token",
        "code_verifier", "credential", "jwt", "session_id", "session_token", "sig",
        "signature", "__session",
        "x-amz-credential", "x-amz-security-token", "x-amz-signature",
        "x-goog-credential", "x-goog-signature",
    }
)
BEARER_RE = re.compile(r"(?i)\b(bearer|basic)\s+[a-z0-9._~+/=-]+")


def redact_url(raw_url: str) -> str:
    try:
        parsed = urlsplit(raw_url)
        port = parsed.port
    except ValueError:
        return "[invalid-url]"
    host = parsed.hostname or ""
    netloc = f"{host}:{port}" if port else host
    if parsed.query:
        pairs = [
            (k, "[REDACTED]" if k.lower() in SENSITIVE_QUERY_KEYS else v)
            for k, v in parse_qsl(parsed.query, keep_blank_values=True)
        ]
        query = urlencode(pairs)
    else:
        query = ""
    return urlunsplit((parsed.scheme, netloc, parsed.path, query, ""))


def redact_text(text: str) -> str:
    return BEARER_RE.sub(r"\1 [REDACTED]", text)
