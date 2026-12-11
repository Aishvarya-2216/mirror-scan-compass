"""Independent strategies choose actions from the discovered controls."""

from abc import ABC, abstractmethod

from playwright.async_api import TimeoutError as BrowserTimeout

from .controls import FOCUS, SELECTOR, reviewed_fixture
from .models import Control, PersonaName
from .session import Session


class Persona(ABC):
    mobile = False
    latency_ms = 0

    @abstractmethod
    async def run(self, session: Session) -> Control | None:
        """Exercise the page and optionally choose a safe link to follow."""


async def toggle(session: Session, button: Control, *, touch: bool = False) -> None:
    await session.activate(button, touch=touch)
    expanded = await session.page.locator("#" + button.id).get_attribute(
        "aria-expanded"
    )
    session.check(f"{button.label} expanded", "true", expanded)


class Normal(Persona):
    async def run(self, session: Session) -> Control | None:
        buttons = [c for c in session.controls if c.permission == "toggle"]
        session.rng.shuffle(buttons)
        for button in buttons:
            await toggle(session, button)
        links = [c for c in session.controls if c.permission == "follow"]
        return session.rng.choice(links) if links else None


async def await_preview(session: Session) -> None:
    session.record("wait", "preview completion")
    output = session.page.locator('#summary[data-pending="0"]')
    try:
        await output.wait_for(state="attached", timeout=2500)
    except BrowserTimeout:
        session.check("Preview completed within 2500 ms", True, False, "loading")
    else:
        session.check(
            "Preview displayed", True, bool(await output.inner_text()), "loading"
        )


class Impatient(Persona):
    latency_ms = 600

    async def run(self, session: Session) -> None:
        button = next((c for c in session.controls if c.permission == "preview"), None)
        if not button:
            return
        await session.activate(button)
        # No sleep between clicks. Count actual outstanding preview operations.
        await session.activate(button)
        pending = await session.page.locator("#summary").get_attribute("data-pending")
        session.check("Concurrent preview loads", 1, pending, "loading")
        await await_preview(session)


class Confused(Persona):
    async def run(self, session: Session) -> Control | None:
        field = next((c for c in session.controls if c.permission == "email"), None)
        if field:
            invalid = session.rng.choice(
                ["missing-domain@", "no-at-sign", "@example.invalid"]
            )
            for value in (invalid, ""):
                await session.fill_email(field, value)
                valid = await session.page.locator("#contact").evaluate(
                    "el => el.validity.valid"
                )
                session.check(
                    "Invalid email accepted"
                    if value
                    else "Empty required field accepted",
                    False,
                    valid,
                )
        # Leave the unfinished form via Help. Never submit it.
        return next(
            (
                c
                for c in session.controls
                if c.permission == "follow" and c.id == "help"
            ),
            None,
        )


class Keyboard(Persona):
    async def run(self, session: Session) -> None:
        session.record("inspect", "keyboard reachability")
        tabbable = []
        for control in session.controls:
            if control.disabled:
                continue
            if control.tab_index < 0:
                session.check(
                    f"{control.label} in tab sequence", True, False, "accessibility"
                )
            else:
                tabbable.append(control)
        # Even Tab can trigger arbitrary key handlers on unreviewed documents.
        if not reviewed_fixture(session.page, session.network):
            return
        for control in tabbable:
            session.record("press", "keyboard", "Tab")
            await session.page.keyboard.press("Tab")
            focus = await session.page.evaluate(FOCUS, SELECTOR)
            session.check(
                "Focus index in document order",
                control.index,
                focus["index"],
                "accessibility",
            )
            session.check(
                f"Focus indicator on control {focus['index']}",
                True,
                focus["indicator"],
                "accessibility",
            )


class Mobile(Persona):
    mobile = True

    async def run(self, session: Session) -> None:
        session.record("inspect", "mobile layout")
        overflow = await session.page.evaluate(
            "() => Math.max(0, document.documentElement.scrollWidth - document.documentElement.clientWidth)"
        )
        session.check("Horizontal overflow in pixels", 0, overflow, "layout")
        for control in session.controls:
            # A control below the fold may simply need vertical scrolling.
            if not control.disabled and control.position != "offscreen":
                session.check(
                    f"{control.label} touch target",
                    "visible",
                    control.position,
                    "layout",
                )
        available = [c for c in session.controls if c.permission == "toggle"]
        if available:
            await toggle(session, session.rng.choice(available), touch=True)


class SlowNetwork(Persona):
    latency_ms = 800

    async def run(self, session: Session) -> None:
        button = next((c for c in session.controls if c.permission == "preview"), None)
        if not button:
            return
        await session.activate(button)
        session.record("inspect", "pending preview")
        pending = await session.page.locator("#summary").get_attribute("data-pending")
        if pending == "1":
            busy = await session.page.locator(
                '#preview:disabled, [aria-busy="true"]:visible, [role="progressbar"]:visible'
            ).count()
            session.check("Loading feedback while waiting", True, busy > 0, "loading")
        await await_preview(session)


PERSONAS: dict[PersonaName, Persona] = {
    "normal": Normal(),
    "impatient": Impatient(),
    "confused": Confused(),
    "keyboard": Keyboard(),
    "mobile": Mobile(),
    "slow_network": SlowNetwork(),
}
