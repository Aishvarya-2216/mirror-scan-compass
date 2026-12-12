"""Detector for uncaught JavaScript exceptions."""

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


class JavaScriptExceptionDetector(Detector):
    """One finding per distinct uncaught exception message.

    Real browser ``pageerror`` events are authoritative, so confidence is high.
    """

    name = "javascript_exception"
    categories = (BugCategory.javascript_exception,)

    def detect(self, data: DetectionInput) -> list[BugFinding]:
        findings: list[BugFinding] = []
        seen: set[str] = set()
        for message in data.page.javascript_errors:
            if not message or message in seen:
                continue
            seen.add(message)
            findings.append(
                make_finding(
                    data=data,
                    category=BugCategory.javascript_exception,
                    title="Uncaught JavaScript exception",
                    description=(
                        "The page threw an uncaught exception during load or "
                        "interaction, which usually means part of the page failed."
                    ),
                    key=f"error:{message}",
                    severity=Severity.high,
                    confidence=Confidence.high,
                    expected="No uncaught exceptions are thrown.",
                    actual=message,
                    repro_steps=[
                        ReproductionStep(
                            index=1,
                            action=f"Load {data.page.url}",
                            expected="The page loads without errors.",
                            actual="An uncaught exception was logged to the console.",
                        )
                    ],
                    evidence=[
                        Evidence(
                            kind="console",
                            summary="Uncaught exception captured by the browser",
                            data={"message": message},
                        )
                    ],
                    observations=[f"Uncaught exception: {message}"],
                    remediation=(
                        "Guard the failing code path or handle the error so the "
                        "exception does not escape."
                    ),
                )
            )
        return findings
