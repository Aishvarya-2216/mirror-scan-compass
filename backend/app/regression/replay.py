"""Controlled replay of structured regression tests against approved fixtures.

**This module never executes generated source code.** A generated test is *data*:
a list of :class:`~app.regression.models.RegressionAction` and
:class:`~app.regression.models.RegressionAssertion` values drawn from closed
enums. The executor is a fixed interpreter for exactly those values, so there is
no path from a test (or from a caller) to arbitrary code.

Safety properties preserved from the scanner:

* the target is an already-approved :class:`~app.policy.Target` (origin
  allowlisting and DNS pinning stay in force; the executor cannot reach any other
  host),
* every visit runs through :class:`~app.network.Network` with its own
  :class:`~app.network.Budget`, so request and byte limits, offline mode,
  redirect/compression refusal and WebSocket blocking all still apply,
* each test runs in a fresh, isolated browser context that is always closed —
  cookies, storage and route handlers never leak between tests.

Outcomes follow the specification: ``passed``, ``failed``, ``unsupported`` (the
test could not be run as written) or ``inconclusive`` (the environment, not the
application, prevented a verdict).
"""

from __future__ import annotations

import asyncio
import re
from contextlib import AbstractAsyncContextManager
from time import perf_counter
from typing import Self

from playwright.async_api import Browser, Page, Response
from playwright.async_api import Error as BrowserError
from playwright.async_api import Locator as PlaywrightLocator
from playwright.async_api import TimeoutError as BrowserTimeout

from ..detection.signals import ACCESSIBLE_NAME
from ..network import Budget
from ..policy import Blocked, Target
from ..scanner import browser_session, open_page
from .actions import is_executable
from .export import HORIZONTAL_OVERFLOW_JS
from .locators import control_role, id_selector
from .models import (
    ActionKind,
    AssertionKind,
    GeneratedTest,
    Locator,
    LocatorStrategy,
    ReplayOutcome,
    ReplayResult,
    ReplayStatus,
)

#: A single-line, script-free name that also reads well in reports.
_OUTCOME_TO_STATUS = {
    ReplayOutcome.passed: ReplayStatus.passed,
    ReplayOutcome.failed: ReplayStatus.failed,
    ReplayOutcome.unsupported: ReplayStatus.unsupported,
    ReplayOutcome.inconclusive: ReplayStatus.inconclusive,
}


def locator_expression(locator: Locator) -> str:
    """Return the Python-side Playwright expression for a locator (for reports)."""
    if locator.strategy is LocatorStrategy.test_id:
        return f'get_by_test_id({locator.value!r})'
    if locator.strategy is LocatorStrategy.role_name:
        return (
            f"get_by_role({locator.value!r}, name={locator.name!r})"
            if locator.name
            else f"get_by_role({locator.value!r})"
        )
    if locator.strategy is LocatorStrategy.label:
        return f"get_by_label({locator.value!r})"
    if locator.strategy is LocatorStrategy.element_id:
        return f"locator({id_selector(locator.value)!r})"
    return f"locator({locator.value!r})"


def _locator(page: Page, locator: Locator) -> PlaywrightLocator:
    if locator.strategy is LocatorStrategy.test_id:
        return page.get_by_test_id(locator.value)
    if locator.strategy is LocatorStrategy.role_name:
        if not control_role(locator.value):
            raise BrowserError("Unsupported interactive role.")
        return page.get_by_role(locator.value, name=locator.name or None)
    if locator.strategy is LocatorStrategy.label:
        return page.get_by_label(locator.value)
    if locator.strategy is LocatorStrategy.element_id:
        return page.locator(id_selector(locator.value))
    return page.locator(locator.value)


def _size(value: str) -> tuple[int, int]:
    width, _, height = value.partition("x")
    return int(width or 0), int(height or 0)


def _mobile_for(test: GeneratedTest) -> bool:
    """Return whether the replay must emulate a phone viewport.

    The device recorded by the detector is authoritative: a ``mobile_overflow``
    finding is only ever produced on a mobile viewport, so replaying it on a
    desktop viewport would silently hide the very bug it regresses. The width is
    used as a fallback for tests that record a phone-sized viewport without a
    device label.
    """
    if test.device == "mobile":
        return True
    width = test.viewport.get("width")
    if width is None:
        for action in test.actions:
            if action.kind is ActionKind.set_viewport:
                width = _size(action.value)[0]
                break
    return bool(width is not None and width <= 480)


class _Run:
    """Mutable state collected while one test is replayed in one page."""

    def __init__(self, test: GeneratedTest) -> None:
        self.test = test
        self.console_errors: list[str] = []
        self.failed_requests: list[str] = []
        self.request_counts: dict[str, int] = {}
        self.response: Response | None = None
        self.evidence: list[str] = []
        self.locator_matches: dict[str, int] = {}


def _attach_listeners(run: _Run, page: Page) -> None:
    def on_page_error(error: object) -> None:
        run.console_errors.append(str(error))

    def on_response(response) -> None:
        if response.status >= 400:
            run.failed_requests.append(response.url)

    def on_request_failed(request) -> None:
        run.failed_requests.append(request.url)

    def on_request(request) -> None:
        run.request_counts[request.url] = run.request_counts.get(request.url, 0) + 1

    page.on("pageerror", on_page_error)
    page.on("response", on_response)
    page.on("requestfailed", on_request_failed)
    page.on("request", on_request)


async def _run_actions(run: _Run, page: Page) -> str:
    """Execute the structured actions. Return an error string, or "" on success."""
    for action in run.test.actions:
        timeout = action.timeout_ms or 5000
        if action.kind is ActionKind.set_viewport:
            width, height = _size(action.value)
            await page.set_viewport_size({"width": width, "height": height})
            run.evidence.append(f"set viewport to {width}x{height}")
        elif action.kind is ActionKind.goto:
            run.response = await page.goto(action.url, wait_until="load")
            run.evidence.append(f"navigated to {action.url}")
        elif action.kind is ActionKind.click and action.locator is not None:
            await _locator(page, action.locator).click(timeout=timeout)
            run.evidence.append(f"clicked {locator_expression(action.locator)}")
        elif action.kind is ActionKind.fill and action.locator is not None:
            await _locator(page, action.locator).fill(action.value, timeout=timeout)
            run.evidence.append(f"filled {locator_expression(action.locator)}")
        elif action.kind is ActionKind.press:
            async with asyncio.timeout(timeout / 1000):
                await page.keyboard.press(action.value)
            run.evidence.append(f"pressed {action.value}")
        elif action.kind is ActionKind.wait_for and action.locator is not None:
            await _locator(page, action.locator).wait_for(
                state=action.state or "visible", timeout=timeout
            )
            run.evidence.append(f"waited for {locator_expression(action.locator)}")
    return ""


async def _count(run: _Run, page: Page, locator: Locator) -> int:
    key = f"{locator.strategy.value}:{locator.value}"
    if locator.name:
        key = f"{key}:{locator.name}"
    count = await _locator(page, locator).count()
    run.locator_matches[key] = count
    return count


_CLICKABLE_JS = """
el => {
    const r = el.getBoundingClientRect();
    const top = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    return !!top && (el === top || el.contains(top));
}
"""


async def _evaluate_assertion(run: _Run, page: Page, assertion) -> tuple[bool, str]:
    """Return ``(passed, detail)``. Raises ``BrowserError`` if it cannot decide."""
    kind = assertion.kind

    if kind is AssertionKind.response_ok:
        if run.response is None:
            return False, "no document response was recorded"
        ok = bool(run.response.ok)
        return ok, f"document responded with HTTP {run.response.status}"

    if kind is AssertionKind.no_failed_requests:
        offenders = [url for url in run.failed_requests if assertion.match in url]
        return not offenders, f"failed requests matching {assertion.match!r}: {offenders}"

    if kind is AssertionKind.no_console_errors:
        offenders = [
            message
            for message in run.console_errors
            if not assertion.match or assertion.match in message
        ]
        return not offenders, f"console errors matching {assertion.match!r}: {offenders}"

    if kind is AssertionKind.locator_visible:
        count = await _count(run, page, assertion.locator)
        if count != 1:
            return False, f"expected exactly 1 match, found {count}"
        visible = await _locator(page, assertion.locator).is_visible()
        return visible, f"visible={visible}"

    if kind is AssertionKind.locator_clickable:
        count = await _count(run, page, assertion.locator)
        if count != 1:
            return False, f"expected exactly 1 match, found {count}"
        reachable = await _locator(page, assertion.locator).evaluate(_CLICKABLE_JS)
        return bool(reachable), f"click reaches the control={bool(reachable)}"

    if kind is AssertionKind.locator_has_accessible_name:
        count = await _count(run, page, assertion.locator)
        if count != 1:
            return False, f"expected exactly 1 match, found {count}"
        named = await _locator(page, assertion.locator).evaluate(ACCESSIBLE_NAME)
        return bool(named), f"accessible name present={bool(named)}"

    if kind is AssertionKind.locator_keyboard_focusable:
        count = await _count(run, page, assertion.locator)
        if count != 1:
            return False, f"expected exactly 1 match, found {count}"
        tab_index = await _locator(page, assertion.locator).evaluate(
            "el => el.tabIndex"
        )
        return int(tab_index) >= 0, f"tabIndex={tab_index}"

    if kind is AssertionKind.field_rejects_empty:
        count = await _count(run, page, assertion.locator)
        if count != 1:
            return False, f"expected exactly 1 match, found {count}"
        rejected = await _locator(page, assertion.locator).evaluate(
            "el => el.value === '' && !el.validity.valid"
        )
        return bool(rejected), f"empty value rejected={bool(rejected)}"

    if kind is AssertionKind.no_horizontal_overflow:
        # The same snippet the generated TypeScript uses, so the interpreter and
        # the exported spec can never disagree about what overflow means.
        overflow = await page.evaluate(HORIZONTAL_OVERFLOW_JS)
        metrics = await page.evaluate(
            "() => ({"
            "inner: window.innerWidth,"
            "client: document.documentElement.clientWidth,"
            "scroll: document.documentElement.scrollWidth})"
        )
        return (
            int(overflow) <= assertion.max_overflow_px,
            f"horizontal overflow={int(overflow)}px "
            f"(limit {assertion.max_overflow_px}px; "
            f"innerWidth={metrics['inner']} clientWidth={metrics['client']} "
            f"scrollWidth={metrics['scroll']})",
        )

    if kind is AssertionKind.no_duplicate_requests:
        duplicates = {
            url: count
            for url, count in run.request_counts.items()
            if count > 1 and url != run.test.target_url
        }
        return not duplicates, f"duplicate requests: {duplicates}"

    if kind is AssertionKind.page_url_matches:
        matched = re.search(assertion.match, page.url) is not None
        return matched, f"current url {page.url!r} matching {assertion.match!r}"

    return False, f"unsupported assertion kind {kind.value}"


class ReplayExecutor:
    """Replays structured tests against one approved target.

    Use it as an async context manager to reuse a single browser across many
    tests; the browser is always closed on exit. :func:`replay` is the
    one-shot convenience wrapper that opens and closes its own browser.
    """

    def __init__(self, target: Target) -> None:
        self.target = target
        self._session: AbstractAsyncContextManager[Browser] | None = None
        self.browser: Browser | None = None

    async def __aenter__(self) -> Self:
        # A live URL may be approved for passive inspection, never for replay.
        if not self.target.address.is_loopback:
            raise Blocked("Replay is limited to local fixtures.")
        self._session = browser_session(self.target)
        self.browser = await self._session.__aenter__()
        return self

    async def __aexit__(self, *exc_info) -> None:
        if self._session is not None:
            await self._session.__aexit__(*exc_info)
            self._session = None
            self.browser = None

    async def run(self, test: GeneratedTest) -> ReplayResult:
        """Replay one test and record the outcome on the test itself."""
        if self.browser is None:
            raise RuntimeError("ReplayExecutor must be used as an async context manager.")
        result = await self._run(test, self.browser)
        test.replay_status = _OUTCOME_TO_STATUS[result.outcome]
        test.execution_duration_ms = result.duration_ms
        test.failure_evidence = (
            list(result.evidence) if result.outcome is ReplayOutcome.failed else []
        )
        return result

    async def _run(self, test: GeneratedTest, browser: Browser) -> ReplayResult:
        started = perf_counter()

        def finish(
            outcome: ReplayOutcome,
            *,
            run: _Run | None = None,
            failed_assertion: str = "",
            message: str = "",
            assertions_run: int = 0,
            assertions_passed: int = 0,
        ) -> ReplayResult:
            duration_ms = int((perf_counter() - started) * 1000)
            return ReplayResult(
                test_id=test.test_id,
                target_url=test.target_url,
                outcome=outcome,
                duration_ms=duration_ms,
                assertions_run=assertions_run,
                assertions_passed=assertions_passed,
                failed_assertion=failed_assertion,
                message=message,
                evidence=list(run.evidence) if run else [],
                console_errors=list(run.console_errors) if run else [],
                failed_requests=list(run.failed_requests) if run else [],
                locator_matches=dict(run.locator_matches) if run else {},
            )

        if not is_executable(test):
            return finish(
                ReplayOutcome.unsupported,
                message="This finding could not be turned into an executable test.",
            )

        run = _Run(test)
        try:
            async with open_page(
                browser, self.target, Budget(), mobile=_mobile_for(test)
            ) as (page, _network):
                _attach_listeners(run, page)
                try:
                    await _run_actions(run, page)
                except (TimeoutError, BrowserTimeout, BrowserError) as exc:
                    # The application did not respond as the test assumes. That
                    # is not evidence the bug is fixed, so the verdict is
                    # inconclusive rather than failed.
                    run.evidence.append(f"action error: {exc}")
                    return finish(
                        ReplayOutcome.inconclusive,
                        run=run,
                        message=f"A recorded action could not be performed: {exc}",
                    )

                passed = 0
                failed: list[str] = []
                errored = False
                for assertion in test.assertions:
                    try:
                        ok, detail = await _evaluate_assertion(run, page, assertion)
                    except (TimeoutError, BrowserTimeout, BrowserError) as exc:
                        errored = True
                        run.evidence.append(f"assertion error: {exc}")
                        continue
                    label = assertion.description or assertion.kind.value
                    run.evidence.append(f"{'PASS' if ok else 'FAIL'}: {label} ({detail})")
                    if ok:
                        passed += 1
                    else:
                        failed.append(f"{label} ({detail})")
        except (BrowserError, OSError) as exc:
            return finish(
                ReplayOutcome.inconclusive,
                run=run,
                message=f"The replay could not run: {exc}",
            )

        assertions_run = len(test.assertions)
        if failed:
            return finish(
                ReplayOutcome.failed,
                run=run,
                failed_assertion=failed[0],
                message="; ".join(failed),
                assertions_run=assertions_run,
                assertions_passed=passed,
            )
        if passed == assertions_run:
            return finish(
                ReplayOutcome.passed,
                run=run,
                message="All assertions held.",
                assertions_run=assertions_run,
                assertions_passed=passed,
            )
        return finish(
            ReplayOutcome.inconclusive,
            run=run,
            message=(
                "Some assertions could not be evaluated"
                + (" (browser error)." if errored else ".")
            ),
            assertions_run=assertions_run,
            assertions_passed=passed,
        )


async def replay(test: GeneratedTest, target: Target) -> ReplayResult:
    """Replay a single test against ``target`` in a fresh, self-closing browser."""
    async with ReplayExecutor(target) as executor:
        return await executor.run(test)
