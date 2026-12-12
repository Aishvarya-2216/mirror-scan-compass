"""The central detection orchestrator.

Responsibilities:

1. run every registered detector over the supplied observation,
2. set the verification status from confidence (never confirm a guess),
3. de-duplicate findings by fingerprint while preserving every affected
   location and persona,
4. return a deterministically ordered :class:`DetectionReport`.

The engine performs no I/O, so it is safe to call from the crawler, from the
persona simulations, and directly from tests.
"""

from __future__ import annotations

import time

from .detectors import build_detectors
from .interface import Detector
from .models import (
    BugFinding,
    DetectionInput,
    DetectionReport,
    VerificationStatus,
)
from .rules import (
    CONFIDENCE_RANK,
    SEVERITY_RANK,
    stronger_confidence,
    verification_for,
    worse_severity,
)


class DetectionEngine:
    """Runs detectors and merges their findings."""

    def __init__(self, detectors: list[Detector] | None = None) -> None:
        self.detectors = list(detectors) if detectors is not None else build_detectors()

    @property
    def detector_names(self) -> list[str]:
        return [detector.name for detector in self.detectors]

    def run(self, data: DetectionInput) -> DetectionReport:
        """Run the engine over a single observation."""
        return self.run_all([data])

    def run_all(self, inputs: list[DetectionInput]) -> DetectionReport:
        """Run over many observations and merge the results."""
        started = time.perf_counter()
        collected: list[BugFinding] = []
        for data in inputs:
            for detector in self.detectors:
                collected.extend(detector.detect(data))

        merged = _deduplicate(collected)
        _sort_findings(merged)
        duration_ms = int((time.perf_counter() - started) * 1000)
        return DetectionReport(
            findings=merged,
            detectors_run=self.detector_names,
            duration_ms=duration_ms,
        )


def default_engine() -> DetectionEngine:
    """Return an engine wired with every built-in detector."""
    return DetectionEngine()


def _deduplicate(findings: list[BugFinding]) -> list[BugFinding]:
    """Merge findings that share a fingerprint.

    The first finding becomes the template (so reproducibility evidence is kept
    verbatim) and later duplicates contribute their extra personas, locations
    and occurrence count. Severity and confidence take the strongest seen value.
    """
    merged: dict[str, BugFinding] = {}
    for finding in findings:
        existing = merged.get(finding.fingerprint)
        if existing is None:
            finding.verification = verification_for(finding.confidence)
            merged[finding.fingerprint] = finding
            continue

        existing.severity = worse_severity(existing.severity, finding.severity)
        existing.confidence = stronger_confidence(existing.confidence, finding.confidence)
        existing.verification = verification_for(existing.confidence)
        existing.occurrences += finding.occurrences
        for persona in finding.personas:
            if persona not in existing.personas:
                existing.personas.append(persona)
        for location in finding.locations:
            if location not in existing.locations:
                existing.locations.append(location)
        for observation in finding.observations:
            if observation not in existing.observations:
                existing.observations.append(observation)
    return list(merged.values())


def _sort_findings(findings: list[BugFinding]) -> None:
    """Order findings deterministically: severity, confidence, then identity."""
    findings.sort(
        key=lambda f: (
            -SEVERITY_RANK[f.severity],
            -CONFIDENCE_RANK[f.confidence],
            f.category.value,
            f.url,
            f.fingerprint,
        )
    )


# Re-exported for callers that want the status helper without importing rules.
__all__ = ["DetectionEngine", "VerificationStatus", "default_engine"]
