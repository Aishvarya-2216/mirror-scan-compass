"""One reviewed, manual passive check. Never run from PR CI or the demo."""

import asyncio
import json
import os
from datetime import datetime, timezone
from time import perf_counter

import httpx
from playwright.async_api import Error as BrowserError
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.inspection import inspect_root
from app.policy import Blocked, Policy, parse_url
from app.sites import public_pins

ROOT = "https://braindrainn.streamlit.app/"


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str
    scope: str
    reference: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    expires_at: AwareDatetime
    ipv4: str


def reviewed_pin(approval: str, confirmed_url: str) -> str:
    decision = Review.model_validate_json(approval)
    if (
        confirmed_url != ROOT
        or decision.url != ROOT
        or decision.scope != "passive-root"
        or decision.expires_at <= datetime.now(timezone.utc)
        or len(public_pins(decision.ipv4)) != 1
    ):
        raise ValueError("Missing, expired or mismatched review.")
    return decision.ipv4


async def validate() -> dict:
    if os.getenv("MIRROR_CLOUD") != "1" or os.geteuid() == 0:
        raise ValueError("Requires a private non-root container.")
    pin = reviewed_pin(os.environ["REVIEW"], os.environ["CONFIRMED_URL"])
    policy = Policy(frozenset([ROOT.rstrip("/")]), None)
    try:
        async with asyncio.timeout(15):
            target = await policy.approve(parse_url(ROOT))
            if str(target.address) != pin:
                raise Blocked("DNS differs from the reviewed egress address.")
            result = await inspect_root(target)
            return result.model_dump(mode="json")
    except Blocked as exc:
        return {"incomplete": str(exc)}
    except (OSError, TimeoutError, BrowserError, httpx.HTTPError):
        return {
            "incomplete": "Connection, browser or deadline failure. No website verdict."
        }


if __name__ == "__main__":
    start = perf_counter()
    report = asyncio.run(validate())
    report["duration_ms"] = round((perf_counter() - start) * 1000)
    print(json.dumps(report))
