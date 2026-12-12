"""Stable issue fingerprints.

A fingerprint must be identical every time the *same* issue is observed, across
runs, machines and personas, while still separating distinct issues. We build it
from three things only:

1. the category,
2. a normalised URL (fragment and trailing slash removed, host lower-cased),
3. a stable localizer ("key") such as ``#submit`` or ``asset:<path>``.

Deliberately excluded: timings, request counts and message wording that varies
between runs. Those belong in evidence, never in the fingerprint.
"""

from __future__ import annotations

import hashlib
from urllib.parse import urlsplit, urlunsplit

from .models import BugCategory

_FINGERPRINT_LENGTH = 20


def normalize_url(url: str) -> str:
    """Return a canonical form of ``url`` for fingerprinting."""
    if not url:
        return ""
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    netloc = parts.netloc.lower()
    path = parts.path
    if path.endswith("/") and len(path) > 1:
        path = path.rstrip("/")
    # Query is preserved: distinct queries are distinct resources. Fragment is
    # dropped because it never changes what the server returns.
    return urlunsplit((scheme, netloc, path, parts.query, ""))


def make_fingerprint(category: BugCategory, url: str, key: str = "") -> str:
    """Return a deterministic, collision-resistant fingerprint."""
    raw = "|".join((category.value, normalize_url(url), key.strip().lower()))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:_FINGERPRINT_LENGTH]
