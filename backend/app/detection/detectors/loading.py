"""Detectors for stuck loading indicators and excessive loading delays."""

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
from ..thresholds import (
    SLOW_LOADING_CONFIRM_MS,
    SLOW_LOADING_SUSPECT_MS,
    STUCK_LOADING_MS,
)


class StuckLoadingDetector(Detector):
    """Report a loading state that persisted within a finite observation."""

    name = "stuck_loading"
    categories = (BugCategory.stuck_loading,)

    def detect(self, data: DetectionInput) -> list[BugFinding]:
        loading = data.page.loading
        if loading is None or not loading.pending or loading.completed:
            return []

        # Only claim a stuck state when the page really stayed busy long enough;
        # otherwise the observation is a suspicion that a human should confirm.
        confidence = (
            Confidence.high if loading.pending_ms >= STUCK_LOADING_MS else Confidence.low
        )
        return [
            make_finding(
                data=data,
                category=BugCategory.stuck_loading,
                title="Loading state still active at observation",
                description=(
                    "The page still reported a busy state at the last observation. "
                    "Check whether it clears after the observation window."
                ),
                key="loading",
                severity=Severity.high,
                confidence=confidence,
                expected="The loading state resolves and the page becomes idle.",
                actual=f"Still loading after {loading.pending_ms}ms.",
                repro_steps=[
                    ReproductionStep(
                        index=1,
                        action=f"Open {data.page.url} and observe the loading state",
                        expected="The loading state clears.",
                        actual=f"Loading remained active for {loading.pending_ms}ms.",
                    )
                ],
                evidence=[
                    Evidence(
                        kind="timing",
                        summary="Page stayed busy without completing",
                        data={
                            "pending_ms": loading.pending_ms,
                            "indicator_present": loading.indicator_present,
                            "completed": loading.completed,
                        },
                    )
                ],
                observations=[
                    f"Loading indicator present: {loading.indicator_present}",
                    f"Pending for {loading.pending_ms}ms",
                ],
                remediation=(
                    "Make the request fail fast and clear the loading state, or add a "
                    "timeout with user feedback."
                ),
            )
        ]


class SlowLoadingDetector(Detector):
    """Reports pages or interactions that take unusually long to settle."""

    name = "slow_loading"
    categories = (BugCategory.slow_loading,)

    def detect(self, data: DetectionInput) -> list[BugFinding]:
        duration = self._duration(data)
        if duration < SLOW_LOADING_SUSPECT_MS:
            return []
        # A delayed DOMContentLoaded and completed load are two browser
        # milestones. A long pending indicator or an isolated slow resource
        # alone does not confirm that initial document readiness was delayed.
        parser_delay = (
            data.page.dom_content_loaded_ms is not None and data.page.load_event_ms is not None
            and SLOW_LOADING_SUSPECT_MS <= data.page.dom_content_loaded_ms <= data.page.load_event_ms
        )
        confidence = Confidence.medium if parser_delay or duration >= SLOW_LOADING_CONFIRM_MS else Confidence.low
        return [
            make_finding(
                data=data,
                category=BugCategory.slow_loading,
                title="Excessive loading delay",
                description=(
                    "The page took noticeably longer than expected to become usable, "
                    "which harms perceived performance."
                ),
                key="load_duration",
                severity=Severity.low,
                confidence=confidence,
                expected="The page becomes usable quickly.",
                actual=f"Took {duration}ms to settle.",
                repro_steps=[
                    ReproductionStep(
                        index=1,
                        action=f"Load {data.page.url} and time until it is ready",
                        expected="Ready in under "
                        f"{SLOW_LOADING_SUSPECT_MS}ms.",
                        actual=f"Took {duration}ms.",
                    )
                ],
                evidence=[
                    Evidence(
                        kind="timing",
                        summary="Measured time to settle",
                        data={
                            "duration_ms": duration,
                            "dom_content_loaded_ms": data.page.dom_content_loaded_ms,
                            "load_event_ms": data.page.load_event_ms,
                            "suspect_threshold_ms": SLOW_LOADING_SUSPECT_MS,
                            "confirm_threshold_ms": SLOW_LOADING_CONFIRM_MS,
                        },
                    )
                ],
                observations=[f"Measured duration {duration}ms"],
                remediation=(
                    "Reduce blocking work, defer non-critical scripts, or cache the "
                    "slow resource."
                ),
            )
        ]

    @staticmethod
    def _duration(data: DetectionInput) -> int:
        page = data.page
        if page.load_event_ms is not None:
            return page.load_event_ms
        pending = page.loading.pending_ms if page.loading else 0
        return max(page.load_duration_ms, pending)
