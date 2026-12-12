"""Accessibility detectors: accessible names, keyboard order, focus visibility."""

from __future__ import annotations

from ..interface import Detector, make_finding
from ..models import (
    BugCategory,
    BugFinding,
    Confidence,
    DetectionInput,
    Evidence,
    ReproductionStep,
    Severity,
)

#: Elements that always require an accessible name.
_NAME_REQUIRED_ROLES = {"button", "link", "checkbox", "radio", "tab", "menuitem", "switch"}


class MissingAccessibleNameDetector(Detector):
    """Reports visible controls that expose no accessible name."""

    name = "missing_accessible_name"
    categories = (BugCategory.missing_accessible_name,)

    def detect(self, data: DetectionInput) -> list[BugFinding]:
        findings: list[BugFinding] = []
        for element in data.page.elements:
            if not element.visible or element.disabled:
                continue
            if element.accessible_name.strip():
                continue
            role = element.role or element.tag
            if element.tag not in ("a", "button", "input", "select", "textarea") and (
                role not in _NAME_REQUIRED_ROLES
            ):
                continue
            findings.append(
                make_finding(
                    data=data,
                    category=BugCategory.missing_accessible_name,
                    title="Interactive element has no accessible name",
                    description=(
                        "A control exposes no text an assistive technology can read, "
                        "so screen-reader users cannot tell what it does."
                    ),
                    key=element.locator,
                    severity=Severity.medium,
                    confidence=Confidence.high,
                    expected="Every control exposes an accessible name.",
                    actual=f"{element.locator} exposes an empty name.",
                    repro_steps=[
                        ReproductionStep(
                            index=1,
                            action=f"Open {data.page.url} and inspect {element.locator}",
                            expected="The control has an accessible name.",
                            actual="The accessible name is empty.",
                        )
                    ],
                    evidence=[
                        Evidence(
                            kind="dom",
                            summary="No accessible name could be computed",
                            data={
                                "locator": element.locator,
                                "test_id": element.test_id,
                                "tag": element.tag,
                                "role": element.role,
                                "accessible_name": element.accessible_name,
                            },
                        )
                    ],
                    observations=[f"{element.locator} has an empty accessible name"],
                    remediation=(
                        "Add visible text, an aria-label, or an associated <label> to "
                        "the control."
                    ),
                )
            )
        return findings


class KeyboardNavigationDetector(Detector):
    """Reports interactive elements that cannot be reached with the keyboard."""

    name = "keyboard_navigation"
    categories = (BugCategory.keyboard_navigation,)

    def detect(self, data: DetectionInput) -> list[BugFinding]:
        findings: list[BugFinding] = []
        for element in data.page.elements:
            if not element.visible or element.disabled:
                continue
            if element.in_tab_order:
                continue
            findings.append(
                make_finding(
                    data=data,
                    category=BugCategory.keyboard_navigation,
                    title="Control is unreachable by keyboard",
                    description=(
                        "A visible control is not part of the tab order, so keyboard "
                        "and switch-device users cannot focus or activate it."
                    ),
                    key=element.locator,
                    severity=Severity.medium,
                    confidence=Confidence.high,
                    expected=f"{element.locator} is reachable with the Tab key.",
                    actual=f"{element.locator} has tab index {element.tab_index}.",
                    repro_steps=[
                        ReproductionStep(
                            index=1,
                            action=f"Open {data.page.url} and press Tab repeatedly",
                            expected=f"Focus reaches {element.locator}.",
                            actual=f"{element.locator} is skipped.",
                        )
                    ],
                    evidence=[
                        Evidence(
                            kind="focus",
                            summary="Element is outside the tab order",
                            data={
                                "locator": element.locator,
                                "test_id": element.test_id,
                                "tab_index": element.tab_index,
                                "tag": element.tag,
                                "role": element.role,
                            },
                        )
                    ],
                    observations=[f"{element.locator} is not in the tab order"],
                    remediation=(
                        "Use a native control or add tabindex=0 and the matching "
                        "keyboard handlers."
                    ),
                )
            )
        return findings


class InvisibleFocusDetector(Detector):
    """Reports elements that receive focus without any visible focus indicator.

    Focus styling is measured in the browser after focusing the element, but the
    heuristic cannot cover every custom style, so confidence is medium.
    """

    name = "invisible_focus"
    categories = (BugCategory.invisible_focus,)

    def detect(self, data: DetectionInput) -> list[BugFinding]:
        page = data.page
        if not page.focus_observed:
            return []
        by_index = {el.index: el for el in page.elements}
        findings: list[BugFinding] = []
        reported: set[str] = set()
        for index in page.focus_order:
            element = by_index.get(index)
            if element is None or not element.visible:
                continue
            if element.has_focus_style:
                continue
            if element.locator in reported:
                continue
            reported.add(element.locator)
            findings.append(
                make_finding(
                    data=data,
                    category=BugCategory.invisible_focus,
                    title="Focus indicator is invisible",
                    description=(
                        "An element can receive keyboard focus but shows no visible "
                        "focus ring, so keyboard users lose track of where they are."
                    ),
                    key=element.locator,
                    severity=Severity.medium,
                    confidence=Confidence.medium,
                    expected=f"{element.locator} shows a visible focus indicator.",
                    actual=f"{element.locator} shows no outline or shadow when focused.",
                    repro_steps=[
                        ReproductionStep(
                            index=1,
                            action=f"Open {data.page.url} and Tab to {element.locator}",
                            expected="A focus ring is visible.",
                            actual="No focus indicator is drawn.",
                        )
                    ],
                    evidence=[
                        Evidence(
                            kind="focus",
                            summary="No computed outline or box-shadow when focused",
                            data={"locator": element.locator, "test_id": element.test_id, "tag": element.tag},
                        )
                    ],
                    observations=[f"{element.locator} has no focus-visible styling"],
                    remediation=(
                        "Add a :focus-visible style with a visible outline or shadow."
                    ),
                )
            )
        return findings
