"""Persistent SQLite-backed website registry with owner isolation and risk-based modes."""

from __future__ import annotations

import json
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from .url_safety import CanonicalUrl, canonicalise_public_url
from .verification import (
    OwnershipChallenge,
    VerificationMethod,
    create_challenge,
    verify_challenge,
)

InspectionMode = Literal["public_passive", "verified_owner", "controlled_fixture"]
VerificationStatus = Literal["unverified", "pending", "verified", "expired", "revoked"]
HISTORY_RETENTION_DAYS = 30
HISTORY_ENTRIES_PER_OWNER = 100


@dataclass(frozen=True, slots=True)
class ScanHistoryEntry:
    id: int
    origin: str
    completed_at: str
    device: str
    rendering: str
    pages: int
    findings: int
    requests: int


@dataclass(frozen=True, slots=True)
class WebsiteRecord:
    id: str
    canonical_url: str
    origin: str
    host: str
    owner: str
    verification_status: VerificationStatus
    permitted_mode: InspectionMode
    allowed_scope: tuple[str, ...]
    created_at: datetime
    verification_expires_at: datetime | None
    revoked_at: datetime | None
    security_decisions: tuple[str, ...]


class RegistryError(ValueError):
    """Raised on invalid registry state transitions or owner isolation violations."""


class DynamicRegistry:
    """SQLite-backed single-owner / multi-owner-isolated website registry."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS websites (
                id TEXT PRIMARY KEY,
                canonical_url TEXT NOT NULL,
                origin TEXT NOT NULL,
                host TEXT NOT NULL,
                owner TEXT NOT NULL,
                verification_status TEXT NOT NULL,
                permitted_mode TEXT NOT NULL,
                allowed_scope TEXT NOT NULL,
                created_at TEXT NOT NULL,
                verification_expires_at TEXT,
                revoked_at TEXT,
                security_decisions TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS challenges (
                website_id TEXT PRIMARY KEY,
                host TEXT NOT NULL,
                method TEXT NOT NULL,
                token TEXT NOT NULL,
                expected_record TEXT NOT NULL,
                dns_name TEXT NOT NULL,
                well_known_url TEXT NOT NULL,
                expires_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS scan_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner TEXT NOT NULL,
                origin TEXT NOT NULL,
                completed_at TEXT NOT NULL,
                device TEXT NOT NULL,
                rendering TEXT NOT NULL,
                pages INTEGER NOT NULL,
                findings INTEGER NOT NULL,
                requests INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS scan_history_by_owner ON scan_history (owner, id DESC);
            CREATE INDEX IF NOT EXISTS scan_history_by_age ON scan_history (completed_at);
            """
        )
        with self._conn:
            self._expire_history(datetime.now(timezone.utc))

    def _expire_history(self, now: datetime) -> None:
        cutoff = now - timedelta(days=HISTORY_RETENTION_DAYS)
        self._conn.execute("DELETE FROM scan_history WHERE completed_at <= ?", (cutoff.isoformat(),))

    def record_scan(
        self, site_id: str, *, owner: str, device: Literal["desktop", "tablet", "mobile"],
        rendering: Literal["settled", "partial", "incomplete"], pages: int, findings: int,
        requests: int, now: datetime | None = None,
    ) -> None:
        current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        site = self.get_website(site_id, owner=owner, now=current)
        if site.verification_status in {"revoked", "expired"}:
            raise RegistryError("Website registration was revoked or expired.")
        with self._conn:
            self._expire_history(current)
            self._conn.execute(
                """INSERT INTO scan_history (owner, origin, completed_at, device, rendering, pages, findings, requests)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (owner, site.origin, current.isoformat(), device, rendering, pages, findings, requests),
            )
            self._conn.execute(
                """DELETE FROM scan_history WHERE owner = ? AND id IN
                   (SELECT id FROM scan_history WHERE owner = ? ORDER BY id DESC LIMIT -1 OFFSET ?)""",
                (owner, owner, HISTORY_ENTRIES_PER_OWNER),
            )

    def list_scan_history(self, *, owner: str, now: datetime | None = None) -> list[ScanHistoryEntry]:
        current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        with self._conn:
            self._expire_history(current)
            rows = self._conn.execute(
                """SELECT id, origin, completed_at, device, rendering, pages, findings, requests
                   FROM scan_history WHERE owner = ? ORDER BY id DESC""",
                (owner,),
            ).fetchall()
        return [ScanHistoryEntry(**dict(row)) for row in rows]

    def close(self) -> None:
        self._conn.close()

    def register_website(
        self,
        raw_url: str,
        *,
        owner: str,
        requested_mode: InspectionMode = "public_passive",
        now: datetime | None = None,
    ) -> WebsiteRecord:
        if not owner.strip():
            raise RegistryError("Owner identifier is required.")
        if requested_mode == "controlled_fixture":
            raise RegistryError("Controlled fixtures do not require external URL registration.")

        parsed: CanonicalUrl = canonicalise_public_url(
            raw_url, require_https=(requested_mode == "verified_owner")
        )
        current = now or datetime.now(timezone.utc)
        site_id = secrets.token_hex(16)
        scope = ("passive_public_pages",)
        decisions = (f"canonicalised:{parsed.origin}", "mode:public_passive_default")

        self._conn.execute(
            """
            INSERT INTO websites (
                id, canonical_url, origin, host, owner,
                verification_status, permitted_mode, allowed_scope,
                created_at, verification_expires_at, revoked_at, security_decisions
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                site_id,
                parsed.url,
                parsed.origin,
                parsed.host,
                owner,
                "unverified",
                "public_passive",
                json.dumps(list(scope)),
                current.isoformat(),
                None,
                None,
                json.dumps(list(decisions)),
            ),
        )
        self._conn.commit()
        return self.get_website(site_id, owner=owner, now=current)

    def get_website(
        self, site_id: str, *, owner: str, now: datetime | None = None
    ) -> WebsiteRecord:
        row = self._conn.execute(
            "SELECT * FROM websites WHERE id = ? AND owner = ?", (site_id, owner)
        ).fetchone()
        if row is None:
            raise RegistryError("Website not found for this owner.")

        current = now or datetime.now(timezone.utc)
        status: VerificationStatus = row["verification_status"]
        mode: InspectionMode = row["permitted_mode"]
        expires_at = (
            datetime.fromisoformat(row["verification_expires_at"])
            if row["verification_expires_at"]
            else None
        )
        revoked_at = (
            datetime.fromisoformat(row["revoked_at"]) if row["revoked_at"] else None
        )

        # Enforce time-limited verification expiration.
        if status == "verified" and expires_at is not None and current >= expires_at:
            status = "expired"
            mode = "public_passive"
            self._conn.execute(
                "UPDATE websites SET verification_status = ?, permitted_mode = ? WHERE id = ? AND verification_status = 'verified'",
                (status, mode, site_id),
            )
            self._conn.commit()

        return WebsiteRecord(
            id=row["id"],
            canonical_url=row["canonical_url"],
            origin=row["origin"],
            host=row["host"],
            owner=row["owner"],
            verification_status=status,
            permitted_mode=mode,
            allowed_scope=tuple(json.loads(row["allowed_scope"])),
            created_at=datetime.fromisoformat(row["created_at"]),
            verification_expires_at=expires_at,
            revoked_at=revoked_at,
            security_decisions=tuple(json.loads(row["security_decisions"])),
        )

    def list_websites(self, *, owner: str, now: datetime | None = None) -> list[WebsiteRecord]:
        rows = self._conn.execute(
            "SELECT id FROM websites WHERE owner = ? ORDER BY created_at DESC", (owner,)
        ).fetchall()
        return [self.get_website(row["id"], owner=owner, now=now) for row in rows]

    def start_verification(
        self,
        site_id: str,
        *,
        owner: str,
        method: VerificationMethod,
        now: datetime | None = None,
    ) -> OwnershipChallenge:
        site = self.get_website(site_id, owner=owner, now=now)
        if site.verification_status == "revoked":
            raise RegistryError("Revoked websites cannot be re-verified without re-registration.")
        if not site.origin.startswith("https://"):
            raise RegistryError("Ownership verification requires an HTTPS registration.")
        challenge = create_challenge(site.id, site.host, method, now=now)
        self._conn.execute(
            """
            INSERT OR REPLACE INTO challenges (
                website_id, host, method, token, expected_record, dns_name, well_known_url, expires_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                challenge.website_id,
                challenge.host,
                challenge.method,
                challenge.token,
                challenge.expected_record,
                challenge.dns_name,
                challenge.well_known_url,
                challenge.expires_at.isoformat(),
            ),
        )
        self._conn.execute(
            "UPDATE websites SET verification_status = ? WHERE id = ? AND owner = ?",
            ("pending", site.id, owner),
        )
        self._conn.commit()
        return challenge

    def complete_verification_in_worker(self, site_id: str, *, owner: str) -> tuple[bool, str, WebsiteRecord]:
        worker_registry = DynamicRegistry(self.db_path)
        try:
            return worker_registry.complete_verification(site_id, owner=owner)
        finally:
            worker_registry.close()

    def complete_verification(
        self,
        site_id: str,
        *,
        owner: str,
        dns_lookup=None,
        http_fetch=None,
        verification_days: int = 30,
        now: datetime | None = None,
    ) -> tuple[bool, str, WebsiteRecord]:
        site = self.get_website(site_id, owner=owner, now=now)
        if site.verification_status == "revoked":
            raise RegistryError("Revoked websites cannot complete verification.")
        row = self._conn.execute(
            "SELECT * FROM challenges WHERE website_id = ?", (site.id,)
        ).fetchone()
        if row is None:
            raise RegistryError("No active verification challenge found.")

        challenge = OwnershipChallenge(
            website_id=row["website_id"],
            host=row["host"],
            method=row["method"],
            token=row["token"],
            expected_record=row["expected_record"],
            dns_name=row["dns_name"],
            well_known_url=row["well_known_url"],
            expires_at=datetime.fromisoformat(row["expires_at"]),
        )
        ok, message = verify_challenge(
            challenge, dns_lookup=dns_lookup, http_fetch=http_fetch, now=now
        )
        current = now or datetime.now(timezone.utc)
        if not ok:
            return False, message, self.get_website(site.id, owner=owner, now=current)
        if current >= challenge.expires_at:
            return False, "Verification challenge has expired.", site

        expires_at = current + timedelta(days=verification_days)
        scope = (
            "same_origin_crawl",
            "responsive_layout",
            "accessibility_checks",
            "regression_export",
        )
        decisions = list(site.security_decisions) + [f"verified:{challenge.method}"]
        cursor = self._conn.execute(
            """
            UPDATE websites
            SET verification_status = ?, permitted_mode = ?, allowed_scope = ?,
                verification_expires_at = ?, security_decisions = ?
            WHERE id = ? AND owner = ? AND verification_status = 'pending'
                AND EXISTS (SELECT 1 FROM challenges WHERE website_id = websites.id AND token = ?)
            """,
            (
                "verified",
                "verified_owner",
                json.dumps(list(scope)),
                expires_at.isoformat(),
                json.dumps(decisions),
                site.id,
                owner,
                challenge.token,
            ),
        )
        if cursor.rowcount:
            self._conn.execute(
                "DELETE FROM challenges WHERE website_id = ? AND token = ?", (site.id, challenge.token)
            )
        self._conn.commit()
        updated = self.get_website(site.id, owner=owner, now=current)
        if not cursor.rowcount:
            return False, "Ownership challenge is no longer active.", updated
        return True, message, updated

    def revoke_website(
        self, site_id: str, *, owner: str, now: datetime | None = None
    ) -> WebsiteRecord:
        site = self.get_website(site_id, owner=owner, now=now)
        current = now or datetime.now(timezone.utc)
        decisions = list(site.security_decisions) + ["revoked_by_owner"]
        self._conn.execute(
            """
            UPDATE websites
            SET verification_status = ?, permitted_mode = ?, allowed_scope = ?,
                revoked_at = ?, security_decisions = ?
            WHERE id = ? AND owner = ?
            """,
            (
                "revoked",
                "public_passive",
                json.dumps([]),
                current.isoformat(),
                json.dumps(decisions),
                site.id,
                owner,
            ),
        )
        self._conn.commit()
        return self.get_website(site.id, owner=owner, now=current)
