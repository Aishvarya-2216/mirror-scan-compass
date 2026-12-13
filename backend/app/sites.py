"""Single-owner registration. A registration is never authority to scan.

The writable state contains only requests. An operator provides separate,
read-only, expiring decisions and an independent network allowlist.
"""

import ipaddress
import json
import os
import re
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import HTTPException
from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    field_validator,
)

from .policy import AZURE_PLATFORM_IP, ORIGIN_PATTERN, Policy, origin, parse_url


def public_pins(raw: str) -> frozenset[str]:
    if not raw:
        return frozenset()
    addresses = [ipaddress.IPv4Address(pin) for pin in raw.split(",")]
    if any(
        not ip.is_global or ip.is_multicast or ip == AZURE_PLATFORM_IP
        for ip in addresses
    ):
        raise ValueError("Only public IPv4 pins are supported.")
    return frozenset(str(ip) for ip in addresses)


class AddSite(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    origin: str = Field(max_length=260)

    @field_validator("origin")
    @classmethod
    def bare_https(cls, value: str) -> str:
        if not re.fullmatch(ORIGIN_PATTERN + "/?", value):
            raise ValueError("Expected a bare origin")
        url = parse_url(value)
        if (
            url.scheme != "https"
            or url.port
            or "." not in url.host
            or url.host.replace(".", "").isdigit()
        ):
            raise ValueError("Expected a DNS hostname using HTTPS on port 443")
        return origin(url)


class SiteKey(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: str = Field(pattern="^[a-f0-9]{32}$")


class InspectionRequest(SiteKey):
    mobile: bool = False
    generate_tests: bool = False


class Registration(SiteKey, AddSite):
    owner: str


class Grant(Registration):
    reference: str = Field(pattern=r"^[a-zA-Z0-9._-]{1,80}$")
    scope: Literal["passive-root"]
    expires_at: AwareDatetime


class Site(Registration):
    status: Literal["pending", "approved", "expired", "disabled"]
    expires_at: AwareDatetime | None = None


class Registry:
    """One FastAPI event loop. Mutations are synchronous and atomically replace state."""

    def __init__(
        self,
        owner: str,
        policy: Policy,
        state: Path,
        grants: Path,
        pins: frozenset[str],
    ):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", owner):
            raise ValueError("Set a single MIRROR_OWNER identifier.")
        self.owner = owner
        self.policy = policy
        self.state = state
        self.grants = grants
        self.pins = pins
        self.rows = (
            TypeAdapter(list[Registration]).validate_json(state.read_bytes())
            if state.exists()
            else []
        )

    def _save(self, rows: list[Registration]) -> None:
        tmp = self.state.with_suffix(".tmp")
        tmp.write_text(json.dumps([row.model_dump() for row in rows]))
        os.replace(tmp, self.state)
        self.rows = rows

    def entries(self) -> list[Site]:
        try:
            decisions = TypeAdapter(list[Grant]).validate_json(self.grants.read_bytes())
        except (OSError, ValueError):
            decisions = []  # Missing, unreadable or invalid policy fails closed.
        sites = []
        for row in self.rows:
            if row.owner != self.owner:
                continue
            matches = [
                g
                for g in decisions
                if (g.id, g.owner, g.origin) == (row.id, row.owner, row.origin)
            ]
            item = Site(**row.model_dump(), status="pending")
            if len(matches) == 1:
                item.expires_at = matches[0].expires_at
                if matches[0].expires_at <= datetime.now(timezone.utc):
                    item.status = "expired"
                elif row.origin not in self.policy.allowed_origins or not self.pins:
                    item.status = "disabled"
                else:
                    item.status = "approved"
            sites.append(item)
        return sites

    def add(self, body: AddSite) -> list[Site]:
        if any(s.origin == body.origin for s in self.entries()):
            raise HTTPException(409, "Website already registered.")
        if len(self.rows) >= 32:
            raise HTTPException(409, "Website limit reached.")
        row = Registration(
            id=secrets.token_hex(16), origin=body.origin, owner=self.owner
        )
        self._save([*self.rows, row])
        return self.entries()

    def remove(self, key: SiteKey) -> list[Site]:
        rows = [row for row in self.rows if row.id != key.id or row.owner != self.owner]
        if len(rows) == len(self.rows):
            raise HTTPException(404, "Unknown website.")
        self._save(rows)
        return self.entries()

    def require(self, key: SiteKey) -> str:
        for site in self.entries():
            if site.id == key.id and site.status == "approved":
                return site.origin + "/"
        raise HTTPException(403, "Current administrator approval is required.")
