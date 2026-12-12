"""Detectors for broken links, HTTP errors and network failures.

The key rule here is **policy isolation is not a bug**: requests MIRROR's own
security layer refused (``policy_blocked``) are never reported as website
defects. They are downgraded to a technical observation on the finding instead.
"""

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

_DOCUMENT_ERROR_CATEGORIES = (BugCategory.broken_link, BugCategory.http_error)


class HttpStatusDetector(Detector):
    """Reports the document's own HTTP status when it is an error."""

    name = "http_status"
    categories = _DOCUMENT_ERROR_CATEGORIES

    def detect(self, data: DetectionInput) -> list[BugFinding]:
        page = data.page
        status = page.status_code
        if status < 400:
            return []

        # A 404/410 for a page reached by following a link is a broken link; any
        # other error code is reported as a generic HTTP error.
        if status in (404, 410) and len(data.path) > 1:
            category = BugCategory.broken_link
            title = f"Broken internal link returns HTTP {status}"
            description = (
                "Following an in-site link led to a page that does not exist. "
                "The link should be updated or removed."
            )
            severity = Severity.high
        else:
            category = BugCategory.http_error
            title = f"Page responds with HTTP {status}"
            description = (
                "The page returned a server error status instead of usable content."
            )
            severity = Severity.high if status >= 500 else Severity.medium

        return [
            make_finding(
                data=data,
                category=category,
                title=title,
                description=description,
                key="document",
                severity=severity,
                confidence=Confidence.high,
                expected="The page loads with a 2xx status.",
                actual=f"The server responded with HTTP {status}.",
                repro_steps=[
                    ReproductionStep(
                        index=1,
                        action=f"Request {page.url}",
                        expected="HTTP 2xx",
                        actual=f"HTTP {status}",
                    )
                ],
                evidence=[
                    Evidence(
                        kind="network",
                        summary=f"Document response status {status}",
                        data={"url": page.url, "status_code": status},
                    )
                ],
                observations=[f"Navigation path: {' -> '.join(data.path) or page.url}"],
                remediation="Fix or remove the link, or restore the missing page.",
            )
        ]


class NetworkFailureDetector(Detector):
    """Reports failed sub-resource requests that are not policy-blocked."""

    name = "network_failure"
    categories = (BugCategory.http_error, BugCategory.network_failure)

    def detect(self, data: DetectionInput) -> list[BugFinding]:
        findings: list[BugFinding] = []
        blocked = False

        for request in data.page.failed_requests:
            # Chromium reports the document response too. Its status has
            # already been classified by the document detector.
            if (
                request.url == data.page.url
                and request.status_code == data.page.status_code
            ):
                continue
            if request.policy_blocked:
                # Deliberate isolation, not a defect.
                blocked = True
                continue

            if request.status_code is not None and request.status_code >= 400:
                category = BugCategory.http_error
                title = f"Resource fails with HTTP {request.status_code}"
                description = (
                    "A resource requested by the page could not be loaded because "
                    "the server returned an error status."
                )
                severity = (
                    Severity.high if request.status_code >= 500 else Severity.medium
                )
                expected = "The resource loads successfully."
                actual = f"HTTP {request.status_code}"
            else:
                category = BugCategory.network_failure
                title = "Resource request failed"
                description = (
                    "A resource requested by the page failed at the network layer "
                    "rather than returning an HTTP response."
                )
                severity = Severity.medium
                expected = "The resource loads successfully."
                actual = request.error or "Network error"

            findings.append(
                make_finding(
                    data=data,
                    category=category,
                    title=title,
                    description=description,
                    key=f"resource:{request.url}",
                    severity=severity,
                    confidence=Confidence.medium,
                    expected=expected,
                    actual=actual,
                    repro_steps=[
                        ReproductionStep(
                            index=1,
                            action=f"Load {data.page.url}",
                            expected="All sub-resources load.",
                            actual=f"{request.method} {request.url} -> {actual}",
                        )
                    ],
                    evidence=[
                        Evidence(
                            kind="network",
                            summary=f"{request.method} {request.url} failed",
                            data={
                                "url": request.url,
                                "method": request.method,
                                "status_code": request.status_code,
                                "error": request.error,
                            },
                        )
                    ],
                    observations=[
                        f"Observed while scanning {data.page.url}",
                    ],
                    remediation="Fix the resource URL or restore the missing asset.",
                )
            )

        if blocked and findings:
            for finding in findings:
                finding.observations.append(
                    "Some requests were blocked by MIRROR's security policy and are "
                    "not counted as website failures."
                )
        return findings
