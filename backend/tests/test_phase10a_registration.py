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


def test_history_migrates_existing_registry_and_prunes_summaries(tmp_path, monkeypatch):
    import sqlite3

    from app import dynamic_registry

    monkeypatch.setattr(dynamic_registry, "HISTORY_ENTRIES_PER_OWNER", 2)
    db = tmp_path / "registry.db"
    now = datetime.now(timezone.utc)
    registry = DynamicRegistry(db)
    site = registry.register_website("https://example.com/docs?token=secret", owner="alice")
    other = registry.register_website("https://example.org/", owner="bob")
    registry.close()
    with sqlite3.connect(db) as legacy:
        legacy.execute("DROP TABLE scan_history")

    registry = DynamicRegistry(db)
    assert registry.get_website(site.id, owner="alice") == site
    assert registry.list_scan_history(owner="alice") == []
    for index in range(3):
        registry.record_scan(
            site.id, owner="alice", device="tablet", rendering="partial",
            pages=index + 1, findings=0, requests=2, now=now,
        )
    registry.record_scan(
        other.id, owner="bob", device="desktop", rendering="settled",
        pages=1, findings=0, requests=2, now=now - timedelta(days=31),
    )
    with pytest.raises(RegistryError):
        registry.record_scan(
            site.id, owner="bob", device="desktop", rendering="settled",
            pages=1, findings=0, requests=2, now=now,
        )
    registry.close()

    reopened = DynamicRegistry(db)
    saved = reopened.list_scan_history(owner="alice", now=now)
    assert [(entry.origin, entry.pages) for entry in saved] == [
        ("https://example.com", 3), ("https://example.com", 2),
    ]
    assert "secret" not in repr(saved)
    assert reopened.list_scan_history(owner="bob", now=now) == []
    assert reopened.list_scan_history(owner="alice", now=now + timedelta(days=30)) == []
    reopened.close()
