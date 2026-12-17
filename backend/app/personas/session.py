"""The shared action log and the small set of permitted user inputs."""

from dataclasses import dataclass
from random import Random

from playwright.async_api import Page

from ..models import Finding, FindingKind
from ..network import Network
from ..policy import Blocked
from .controls import reviewed_fixture
from .models import Action, ActionKind, Check, Control, SimulationResult


class ActionLimit(Exception):
    """Stop before the next action, retaining earlier evidence."""


@dataclass
class Session:
    page: Page
    network: Network
    controls: list[Control]
    path: list[str]
    result: SimulationResult
    rng: Random

    def record(self, kind: ActionKind, target: str, value: str | None = None) -> None:
        """Reserve one step before doing anything, including navigation."""
        actions = self.result.actions
        if len(actions) >= self.result.max_actions:
            raise ActionLimit
        actions.append(
            Action(
                step=len(actions) + 1,
                url=self.path[-1],
                kind=kind,
                target=target,
                value=value,
            )
        )

    def check(
        self,
        name: str,
        expected: object,
        actual: object,
        category: FindingKind = "interaction",
    ) -> None:
        check = Check(
            name=name,
            expected=str(expected),
            actual=str(actual),
            passed=str(expected) == str(actual),
        )
        action = self.result.actions[-1]
        action.checks.append(check)
        if not check.passed:
            self.result.findings.append(
                Finding(
                    kind=category,
                    url=self.path[-1],
                    message=f"Step {action.step} {name} expected {expected}, observed {actual}.",
                    path=self.path.copy(),
                )
            )

    def require(self, control: Control, *permissions: str) -> None:
        if (
            not reviewed_fixture(self.page, self.network)
            or control not in self.controls
            or control.permission not in permissions
        ):
            raise Blocked("Interaction is not approved.")

    async def activate(self, control: Control, *, touch: bool = False) -> None:
        self.require(control, "toggle", "preview")
        self.record("tap" if touch else "click", control.id)
        button = self.page.get_by_role("button", name=control.label, exact=True).and_(
            self.page.locator(f'button[type="button"]#{control.id}:enabled')
        )
        if touch:
            await button.tap(timeout=1500)
        else:
            await button.click(timeout=1500)

    async def fill_email(self, control: Control, value: str) -> None:
        self.require(control, "email")
        self.record("fill", control.id, value)
        await self.page.locator('input[type="email"]#contact').fill(value, timeout=1500)

    def follow(self, link: Control) -> str:
        """Schedule a fresh pinned document without executing a link handler."""
        self.require(link, "follow")
        if not link.href:
            raise Blocked("Missing destination.")
        self.network.target.check_request(link.href)
        self.record("follow", link.href)
        return link.href
