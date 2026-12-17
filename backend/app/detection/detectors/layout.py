"""Layout detectors: overlapping controls, obstructed controls, mobile overflow."""

from __future__ import annotations

from itertools import combinations

from ..interface import Detector, make_finding
from ..models import (
    BugCategory,
    BugFinding,
    Confidence,
    DetectionInput,
    ElementSignal,
    Evidence,
    ReproductionStep,
    Severity,
)
from ..thresholds import MOBILE_OVERFLOW_PX, OVERLAP_RATIO


def _visible_interactive(data: DetectionInput) -> list[ElementSignal]:
    return [el for el in data.page.elements if el.visible and not el.disabled]


class OverlapDetector(Detector):
    """Reports pairs of interactive elements whose boxes overlap significantly.

    Geometry alone cannot always prove two controls overlap, so confidence is
    medium and the finding explains how the ratio was computed.
    """

    name = "overlapping_elements"
    categories = (BugCategory.overlapping_elements,)

    def detect(self, data: DetectionInput) -> list[BugFinding]:
        findings: list[BugFinding] = []
        elements = [el for el in _visible_interactive(data) if el.rect.area > 0]
        for first, second in combinations(elements, 2):
            intersection = first.rect.intersection_area(second.rect)
            if intersection <= 0:
                continue
            smaller = min(first.rect.area, second.rect.area)
            ratio = intersection / smaller if smaller else 0.0
            if ratio < OVERLAP_RATIO:
                continue
            order = sorted((first.locator, second.locator))
            key = f"{order[0]}|{order[1]}"
            findings.append(
                make_finding(
                    data=data,
                    category=BugCategory.overlapping_elements,
                    title="Interactive elements overlap",
                    description=(
                        "Two interactive elements occupy the same screen area, so "
                        "clicking one may trigger the other."
                    ),
                    key=key,
                    severity=Severity.medium,
                    confidence=Confidence.medium,
                    expected="Interactive controls do not overlap.",
                    actual=(
                        f"{first.locator} and {second.locator} overlap by "
                        f"{ratio:.0%} of the smaller control."
                    ),
                    repro_steps=[
                        ReproductionStep(
                            index=1,
                            action=f"Open {data.page.url} at the {data.page.device} viewport",
                            expected="Each control has its own space.",
                            actual=f"{first.locator} and {second.locator} share space.",
                        )
                    ],
                    evidence=[
                        Evidence(
                            kind="dom",
                            summary="Bounding boxes that intersect",
                            data={
                                "first": first.locator,
                                "second": second.locator,
                                "overlap_ratio": round(ratio, 3),
                                "first_rect": first.rect.model_dump(),
                                "second_rect": second.rect.model_dump(),
                            },
                        )
                    ],
                    observations=[
                        f"{first.locator} @ {first.rect.model_dump()}",
                        f"{second.locator} @ {second.rect.model_dump()}",
                    ],
                    remediation=(
                        "Give each control its own area or adjust positioning so the "
                        "boxes no longer overlap."
                    ),
                )
            )
        return findings


class ObstructedControlDetector(Detector):
    """Reports controls whose centre is covered by another element.

    The hit-test is performed in the browser with ``elementFromPoint``, so this
    is authoritative evidence: confidence is high.
    """

    name = "obstructed_control"
    categories = (BugCategory.obstructed_control,)

    def detect(self, data: DetectionInput) -> list[BugFinding]:
        findings: list[BugFinding] = []
        for element in _visible_interactive(data):
            if not element.center_covered:
                continue
            covering = element.covering or "another element"
            findings.append(
                make_finding(
                    data=data,
                    category=BugCategory.obstructed_control,
                    title="Control is obstructed",
                    description=(
                        "A visible control cannot be clicked because another "
                        "element sits on top of it at its centre point."
                    ),
                    key=element.locator,
                    severity=Severity.high,
                    confidence=Confidence.high,
                    expected=f"{element.locator} receives the click.",
                    actual=f"{covering} covers the centre of {element.locator}.",
                    repro_steps=[
                        ReproductionStep(
                            index=1,
                            action=f"Open {data.page.url}",
                            expected=f"{element.locator} is clickable.",
                            actual=f"The centre of {element.locator} is covered.",
                        )
                    ],
                    evidence=[
                        Evidence(
                            kind="dom",
                            summary="elementFromPoint hit a different element",
                            data={
                                "target": element.locator,
                                "test_id": element.test_id,
                                "accessible_name": element.accessible_name,
                                "covering": covering,
                                "rect": element.rect.model_dump(),
                            },
                        )
                    ],
                    observations=[f"{element.locator} is covered by {covering}"],
                    remediation="Increase the control's stacking order or remove the overlay.",
                )
            )
        return findings


class MobileOverflowDetector(Detector):
    """Reports horizontal overflow on a mobile viewport."""

    name = "mobile_overflow"
    categories = (BugCategory.mobile_overflow,)

    def detect(self, data: DetectionInput) -> list[BugFinding]:
        page = data.page
        if page.device not in {"mobile", "tablet"}:
            return []
        if page.horizontal_overflow_px <= MOBILE_OVERFLOW_PX:
            return []

        offenders = sorted(
            el.locator
            for el in page.elements
            if el.rect.x + el.rect.width > page.viewport.get("width", 0) + MOBILE_OVERFLOW_PX
        )
        return [
            make_finding(
                data=data,
                category=BugCategory.mobile_overflow,
                title=f"Content overflows the {page.device} viewport",
                description=(
                    f"The page is wider than the {page.device} viewport, forcing horizontal "
                    "scrolling and hiding content off-screen."
                ),
                key="viewport",
                severity=Severity.medium,
                confidence=Confidence.high,
                expected="Content fits within the viewport width.",
                actual=f"Content is {page.horizontal_overflow_px}px wider than the viewport.",
                repro_steps=[
                    ReproductionStep(
                        index=1,
                        action=f"Open {data.page.url} on a {page.device} viewport "
                        f"({page.viewport.get('width')}x{page.viewport.get('height')})",
                        expected="No horizontal scrolling is required.",
                        actual=f"Page overflows by {page.horizontal_overflow_px}px.",
                    )
                ],
                evidence=[
                    Evidence(
                        kind="metric",
                        summary="scrollWidth exceeds clientWidth",
                        data={
                            "overflow_px": page.horizontal_overflow_px,
                            "viewport": page.viewport,
                            "offenders": offenders[:10],
                        },
                    )
                ],
                observations=[f"Overflowing elements: {', '.join(offenders[:5]) or 'n/a'}"],
                remediation="Make the layout responsive so it fits the viewport width.",
            )
        ]
