"""Detectors for interrupted journeys and anomalies from repeated interactions."""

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


class InterruptedJourneyDetector(Detector):
    """Reports a persona journey that could not be completed."""

    name = "interrupted_journey"
    categories = (BugCategory.interrupted_journey,)

    def detect(self, data: DetectionInput) -> list[BugFinding]:
        journey = data.journey
        if journey is None or journey.completed:
            return []
        reason = journey.interruption or "The journey stopped before completing."
        return [
            make_finding(
                data=data,
                category=BugCategory.interrupted_journey,
                title="User journey was interrupted",
                description=(
                    "A scripted user journey could not be finished, so the user is "
                    "blocked from completing the task."
                ),
                key=f"journey:{journey.interruption or 'unknown'}",
                severity=Severity.high,
                confidence=Confidence.high,
                expected="The journey completes all planned steps.",
                actual=f"Stopped after {journey.steps} of {journey.planned} steps: {reason}",
                repro_steps=[
                    ReproductionStep(
                        index=1,
                        action=f"Run the {data.persona} journey from {data.page.url}",
                        expected=f"All {journey.planned} steps complete.",
                        actual=f"Stopped after {journey.steps} steps.",
                    )
                ],
                evidence=[
                    Evidence(
                        kind="timing",
                        summary="Journey did not reach its final step",
                        data={
                            "steps_completed": journey.steps,
                            "steps_planned": journey.planned,
                            "interruption": journey.interruption,
                        },
                    )
                ],
                observations=[f"Interruption: {reason}"],
                remediation=(
                    "Reproduce the blocking step and remove the cause of the "
                    "interruption."
                ),
            )
        ]


class RepeatedInteractionDetector(Detector):
    """Reports behaviour that only appears when an action is repeated."""

    name = "repeated_interaction"
    categories = (BugCategory.repeated_interaction,)

    def detect(self, data: DetectionInput) -> list[BugFinding]:
        journey = data.journey
        if journey is None:
            return []
        findings: list[BugFinding] = []
        for signal in journey.repeated:
            if signal.count <= signal.expected:
                continue
            # Duplicated network traffic or a thrown error are hard evidence;
            # an unexplained visual change alone is only a suspicion.
            if signal.duplicate_requests > 0 or signal.error:
                confidence = Confidence.medium
            else:
                confidence = Confidence.low
            detail = signal.error or (
                f"{signal.count} activations triggered "
                f"{signal.duplicate_requests} duplicate requests"
            )
            findings.append(
                make_finding(
                    data=data,
                    category=BugCategory.repeated_interaction,
                    title="Repeated interaction causes unexpected behaviour",
                    description=(
                        "Activating the same control more than once produced extra "
                        "requests or an error, which can duplicate actions or corrupt "
                        "state."
                    ),
                    key=f"repeat:{signal.target}",
                    severity=Severity.medium,
                    confidence=confidence,
                    expected=(
                        f"Repeating {signal.target} stays safe (no duplicate side "
                        "effects)."
                    ),
                    actual=detail,
                    repro_steps=[
                        ReproductionStep(
                            index=1,
                            action=f"Open {data.page.url}",
                            expected="The control can be reused safely.",
                            actual="Repeating the action changes the outcome.",
                        ),
                        ReproductionStep(
                            index=2,
                            action=f"Activate {signal.target} {signal.count} times quickly",
                            expected=f"At most {signal.expected} side effect occurs.",
                            actual=detail,
                        ),
                    ],
                    evidence=[
                        Evidence(
                            kind="network",
                            summary="Duplicate side effects from repeated activation",
                            data={
                                "target": signal.target,
                                "activations": signal.count,
                                "duplicate_requests": signal.duplicate_requests,
                                "error": signal.error,
                            },
                        )
                    ],
                    observations=[detail],
                    remediation=(
                        "Disable the control while a request is in flight, or make the "
                        "operation idempotent."
                    ),
                )
            )
        return findings
