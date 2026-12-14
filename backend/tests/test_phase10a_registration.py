"""Phase 10A tests: URL safety, ownership verification, and owner-isolated registry."""

from datetime import datetime, timedelta, timezone

import pytest

from app.dynamic_registry import DynamicRegistry, RegistryError
from app.url_safety import UnsafeUrlError, canonicalise_public_url


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "ftp://example.com",
        "javascript:alert(1)",
        "https://user:pass@example.com/",
        "http://localhost:8080/",
        "http://127.0.0.1/",
        "http://[::1]/",
        "http://169.254.169.254/latest/meta-data/",
        "http://168.63.129.16/",
        "http://10.0.0.1/",
        "http://192.168.1.1/",
        "http://2130706433/",
        "http://0x7f000001/",
        "https://example.com:8443/",
        "https://intranet.internal/",
    ],
)
def test_rejects_unsafe_urls(bad_url: str) -> None:
    with pytest.raises(UnsafeUrlError):
        canonicalise_public_url(bad_url)


def test_canonicalises_valid_public_urls() -> None:
    res = canonicalise_public_url("HTTPS://Example.COM:443/docs?a=1#frag")
    assert res.url == "https://example.com/docs?a=1"
    assert res.origin == "https://example.com"
    assert res.host == "example.com"


def test_registry_owner_isolation_verification_and_revocation() -> None:
    reg = DynamicRegistry(":memory:")
    t0 = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
    site = reg.register_website("https://app.example.com/home", owner="alice", now=t0)
    assert site.permitted_mode == "public_passive"
    assert site.verification_status == "unverified"

    with pytest.raises(RegistryError):
        reg.get_website(site.id, owner="bob", now=t0)

    challenge = reg.start_verification(site.id, owner="alice", method="dns_txt", now=t0)
    ok, _, _ = reg.complete_verification(
        site.id,
        owner="alice",
        dns_lookup=lambda _: ["wrong-token"],
        now=t0,
    )
    assert not ok

    ok, _, verified = reg.complete_verification(
        site.id,
        owner="alice",
        dns_lookup=lambda _: [challenge.expected_record],
        verification_days=7,
        now=t0,
    )
    assert ok
    assert verified.permitted_mode == "verified_owner"
    assert verified.verification_status == "verified"

    expired = reg.get_website(site.id, owner="alice", now=t0 + timedelta(days=8))
    assert expired.verification_status == "expired"
    assert expired.permitted_mode == "public_passive"

    revoked = reg.revoke_website(site.id, owner="alice", now=t0 + timedelta(days=9))
    assert revoked.verification_status == "revoked"
    reg.close()
