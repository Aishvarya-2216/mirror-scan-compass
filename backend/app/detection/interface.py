"""The reusable detector interface plus a small finding builder.

Every detector is a class with a ``name``, the ``categories`` it can emit and a
single ``detect(input)`` method. Detectors are pure: same input -> same output,
no I/O, no global state. That contract is what allows the unit tests to exercise
them without a browser.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from .fingerprint import make_fingerprint
from .models import (
    BugCategory,
    BugFinding,
    Confidence,
    DetectionInput,
    Evidence,
    ReproductionStep,
    Severity,
)
from .rules import (
    default_confidence,
    default_severity,
    verification_for,
)


class Detector(ABC):
    """Base class for a single, independently testable detection module."""

    #: stable identifier, surfaced in ``DetectionReport.detectors_run``
    name: str = "detector"
    #: categories this detector is allowed to emit
    categories: tuple[BugCategory, ...] = ()

    @abstractmethod
    def detect(self, data: DetectionInput) -> list[BugFinding]:
        """Return zero or more findings for ``data``."""
        raise NotImplementedError


def make_finding(
    *,
    data: DetectionInput,
    category: BugCategory,
    title: str,
    description: str,
    key: str,
    severity: Severity | None = None,
    confidence: Confidence | None = None,
    expected: str | None = None,
    actual: str | None = None,
    repro_steps: list[ReproductionStep] | None = None,
    evidence: list[Evidence] | None = None,
    observations: list[str] | None = None,
    remediation: str = "",
    url: str | None = None,
) -> BugFinding:
    """Construct a fully populated finding.

    Severity/confidence default to the category baseline and the verification
    status is derived from confidence, guaranteeing a low-confidence issue is
    always reported as suspected.
    """
    resolved_confidence = confidence or default_confidence(category)
    return BugFinding(
        fingerprint=make_fingerprint(category, url or data.page.url, key),
        title=title,
        description=description,
        category=category,
        severity=severity or default_severity(category),
        confidence=resolved_confidence,
        verification=verification_for(resolved_confidence),
        url=url or data.page.url,
        persona=data.persona,
        device=data.page.device,
        viewport=dict(data.page.viewport),
        expected=expected,
        actual=actual,
        repro_steps=repro_steps or [],
        evidence=evidence or [],
        observations=observations or [],
        remediation=remediation,
        personas=[data.persona],
        locations=[url or data.page.url],
    )
