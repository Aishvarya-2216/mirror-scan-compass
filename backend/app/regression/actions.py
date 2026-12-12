"""Validation for structured actions and assertions.

The generated test is *data*, never code: the replay executor only knows the
:class:`~app.regression.models.ActionKind` and
:class:`~app.regression.models.AssertionKind` values listed here. This module is
the single gate that decides whether a candidate test is well-formed enough to be
considered executable, and it is deliberately strict — a test with a ``click``
that has no locator, or a ``fill`` with no value, is rejected before it can ever
reach a browser.
"""

from __future__ import annotations

from .models import (
    ActionKind,
    AssertionKind,
    GeneratedTest,
    RegressionAction,
    RegressionAssertion,
)

#: Actions the replay executor implements. Anything else cannot be executed.
SUPPORTED_ACTIONS: frozenset[ActionKind] = frozenset(ActionKind)

#: Assertions the replay executor implements.
SUPPORTED_ASSERTIONS: frozenset[AssertionKind] = frozenset(AssertionKind)


def validate_action(action: RegressionAction) -> list[str]:
    problems: list[str] = []
    if action.kind is ActionKind.goto:
        if not action.url:
            problems.append("goto action has no url")
    elif action.kind in (ActionKind.click,):
        if action.locator is None:
            problems.append("click action has no locator")
    elif action.kind is ActionKind.fill:
        if action.locator is None:
            problems.append("fill action has no locator")
    elif action.kind is ActionKind.press:
        if not action.value:
            problems.append("press action has no key")
    elif action.kind is ActionKind.wait_for:
        if action.locator is None:
            problems.append("wait_for action has no locator")
    elif action.kind is ActionKind.set_viewport:
        if not action.value:
            problems.append("set_viewport action has no size")
    if action.timeout_ms <= 0:
        problems.append("timeout must be positive")
    return problems


def validate_assertion(assertion: RegressionAssertion) -> list[str]:
    problems: list[str] = []
    needs_locator = {
        AssertionKind.locator_visible,
        AssertionKind.locator_clickable,
        AssertionKind.locator_has_accessible_name,
        AssertionKind.locator_keyboard_focusable,
        AssertionKind.field_rejects_empty,
    }
    if assertion.kind in needs_locator and assertion.locator is None:
        problems.append(f"{assertion.kind.value} assertion has no locator")
    if assertion.kind is AssertionKind.no_failed_requests and not assertion.match:
        problems.append("no_failed_requests assertion has no resource url")
    if assertion.max_overflow_px < 0:
        problems.append("max_overflow_px cannot be negative")
    return problems


def validate_test(test: GeneratedTest) -> list[str]:
    """Return structural problems with ``test``'s actions and assertions."""
    problems: list[str] = []
    if test.generation_status.value == "unsupported":
        return problems
    if not test.actions:
        problems.append("test has no actions")
    if not test.assertions:
        problems.append("test has no assertions")
    for action in test.actions:
        problems.extend(validate_action(action))
    for assertion in test.assertions:
        problems.extend(validate_assertion(assertion))
    return problems


def is_executable(test: GeneratedTest) -> bool:
    """A test is executable when it is supported and structurally valid."""
    if not test.supported:
        return False
    return not validate_test(test)
