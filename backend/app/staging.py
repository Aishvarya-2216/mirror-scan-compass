"""Run a short, reviewed staging journey without browser network access."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from playwright.async_api import Error as BrowserError, Page
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from .network import Network
from .policy import Blocked, Target, origin
from .redaction import redact_url

MAX_STAGING_ACTIONS = 12


class ReviewedAction(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    role: Literal["button", "tab", "menuitem", "checkbox", "combobox", "textbox"]
    name: str = Field(min_length=1, max_length=120)
    kind: Literal["activate", "check_required"] = "activate"


class StagingPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    origin: str
    path: str
    expires_at: datetime
    actions: list[ReviewedAction] = Field(min_length=1, max_length=MAX_STAGING_ACTIONS)


class JourneyStep(BaseModel):
    role: str
    name: str
    status: Literal["observed", "inconclusive"]
    url: str
    state: dict[str, int]


class StagingJourney(BaseModel):
    steps: list[JourneyStep] = Field(default_factory=list)
    stopped_by: str | None = None


def reviewed_plan(file: Path, target: Target) -> StagingPlan:
    if target.url.scheme != "https" or target.url.query:
        raise Blocked("Staging journeys need an exact HTTPS entry URL without a query.")
    try:
        with file.open("rb") as source:
            raw = source.read(64_001)
        if len(raw) > 64_000:
            raise ValueError("review file too large")
        plans = TypeAdapter(list[StagingPlan]).validate_json(raw)
    except (ValueError, OSError) as exc:
        raise Blocked("No readable operator-reviewed staging plan is available.") from exc
    now = datetime.now(timezone.utc)
    matches = [
        plan for plan in plans if plan.origin == origin(target.url)
        and plan.path == target.url.raw_path.decode("ascii") and plan.expires_at.tzinfo is not None
        and plan.expires_at > now
    ]
    if len(matches) != 1:
        raise Blocked("No single active staging plan matches this website and path.")
    return matches[0]


async def run_reviewed_journey(
    page: Page, network: Network, plan: StagingPlan, resumed: asyncio.Event,
) -> StagingJourney:
    # Abort pending transports and deny every new request before executing inputs.
    await network.freeze()
    report = StagingJourney()
    seen: set[tuple[object, ...]] = set()
    for action in plan.actions:
        await resumed.wait()
        if plan.expires_at <= datetime.now(timezone.utc):
            report.stopped_by = "The operator-reviewed staging plan expired."
            break
        location = redact_url(str(network.target.check_request(page.url)))
        state: dict[str, int] = {}
        try:
            control = page.get_by_role(action.role, name=action.name, exact=True)
            if await control.count() != 1:
                raise ValueError("The reviewed locator was missing or ambiguous.")
            if action.kind == "check_required":
                if action.role != "textbox" or not await control.evaluate(
                    "(el) => el.matches('input[required]:is([type=text],[type=email],:not([type]))')",
                    timeout=1000,
                ):
                    raise ValueError("The reviewed required text field was unavailable.")
                await control.fill("", timeout=1500)
                state["value_missing"] = int(await control.evaluate(
                    "(el) => el.validity.valueMissing", timeout=1000,
                ))
            else:
                if not await control.evaluate(
                    "(el) => !el.closest('form, a, [role=link]') && "
                    "!el.matches('[type=submit],[type=reset],[form]')",
                    timeout=1000,
                ):
                    raise ValueError("The reviewed control is a form or navigation action.")
                await control.click(timeout=1500)
            location = redact_url(str(network.target.check_request(page.url)))
            state.update(await page.evaluate("""() => {
                const count = selector => Array.from(document.querySelectorAll(selector))
                    .filter(element => element.getClientRects().length > 0).length;
                return { dialogs: count('dialog[open], [role=dialog]'),
                    expanded: count('[aria-expanded=true]'), selected: count('[aria-selected=true]'),
                    menus: count('[role=menu]') };
            }"""))
        except (ValueError, BrowserError, Blocked):
            report.steps.append(JourneyStep(
                role=action.role, name=action.name, status="inconclusive", url=location, state=state,
            ))
            report.stopped_by = "A reviewed action could not be performed safely."
            break
        report.steps.append(JourneyStep(
            role=action.role, name=action.name, status="observed", url=location, state=state,
        ))
        key = (location, action.role, action.name, tuple(sorted(state.items())))
        if key in seen:
            report.stopped_by = "A reviewed action returned to an already observed state."
            break
        seen.add(key)
    return report
