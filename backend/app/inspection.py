"""A single passive document with a bounded settling window, no interaction."""

import base64

from pydantic import BaseModel, Field

from .crawler import internal_links
from .detection.engine import default_engine
from .detection.models import (
    BugCategory,
    BugFinding,
    Confidence,
    DetectionInput,
    VerificationStatus,
)
from .detection.signals import capture_signals
from .models import Edge, NavigationGraph, Node, PageObservation
from .portable_regression import (
    PortableTestSpec,
    render_combined_portable_spec,
    render_portable_playwright_spec,
)
from .redaction import redact_text, redact_url
from .regression.api import RegressionSuite, build_suite
from .network import Budget
from .policy import Target
from .scanner import MAX_SETTLE_MS, browser_session, observe, open_page


class Inspection(BaseModel):
    page: PageObservation
    graph: NavigationGraph
    suite: RegressionSuite | None = None
    portable_specs: list[str] = Field(default_factory=list)
    combined_portable_spec: str | None = None
    mobile: bool
    screenshot_base64: str
    requests_used: int
    response_bytes: int
    blocked: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    findings: list[BugFinding] = Field(default_factory=list)


def passive_suite(page: PageObservation, findings: list[BugFinding]) -> RegressionSuite:
    """Narrow exports to assertions needing no user text, selectors or interaction."""
    supported = [
        finding
        for finding in findings
        if finding.verification == VerificationStatus.confirmed
        and finding.url == page.url
        and (
            finding.category == BugCategory.mobile_overflow
            or (
                finding.category == BugCategory.http_error
                and page.status_code >= 400
                and all(
                    e.data.get("url", page.url) == page.url for e in finding.evidence
                )
            )
        )
    ]
    return build_suite(supported, page.url)


async def inspect_root(
    target: Target, *, mobile: bool = False, generate_tests: bool = False
) -> Inspection:
    budget = Budget()
    async with (
        browser_session(target) as browser,
        open_page(browser, target, budget, mobile=mobile) as (page, network),
    ):
        # A controlled fixture throws 2.5 s after load. Keep watching for that
        # class of delayed failure inside the existing end-to-end deadline.
        observation = await observe(page, network, crawl=True, settle_ms=MAX_SETTLE_MS)
        # Freeze event lists before processing. No additional document is visited.
        observation = observation.model_copy(deep=True)
        links = dict.fromkeys(
            redact_url(url)
            for url in internal_links(target, observation.internal_links)
        )
        links.pop(observation.url, None)
        observation.internal_links = list(links)
        graph = NavigationGraph(
            nodes=[
                Node(
                    url=observation.url,
                    depth=0,
                    state="scanned",
                    status_code=observation.status_code,
                ),
                *(Node(url=url, depth=1) for url in links),
            ],
            edges=[Edge(source=observation.url, target=url) for url in links],
        )
        for request in observation.failed_requests:
            request.url = redact_url(request.url)
        observation.javascript_errors = [
            redact_text(err) for err in observation.javascript_errors
        ]
        signals = await capture_signals(
            page, observation, device="mobile" if mobile else "desktop"
        )
        screenshot = await page.screenshot(type="png")
        target.check_request(page.url)
        limitations = []
        if network.blocked:
            limitations.append(
                "Requests were blocked by isolation. Rendering may be incomplete."
            )
        if target.url.host.endswith(".streamlit.app"):
            limitations.append(
                "Streamlit needs a WebSocket session. Only its initial HTTP shell was inspected."
            )
        if budget.stopped_by:
            limitations.append(f"Stopped by the {budget.stopped_by} budget.")
        if signals.loading and signals.loading.pending:
            limitations.append("Loading was still in progress at capture.")
        if not await page.evaluate("() => !!document.body?.innerText.trim()"):
            limitations.append(
                "No visible text at capture. Client rendering may be incomplete."
            )
        findings = (
            default_engine()
            .run(
                DetectionInput(page=signals, persona="crawler", path=[observation.url])
            )
            .findings
        )
        if limitations:
            for finding in findings:
                finding.verification = VerificationStatus.suspected
                finding.confidence = Confidence.low
        portable_specs: list[str] = []
        portable_inputs: list[PortableTestSpec] = []
        if generate_tests:
            for finding in findings:
                if finding.verification == VerificationStatus.confirmed:
                    spec_input = PortableTestSpec(
                        finding_id=finding.fingerprint,
                        title=finding.title,
                        base_url=f"{target.url.scheme}://{target.url.host}",
                        path=target.url.path or "/",
                        category=finding.category.value,
                        expected_status=200,
                        mobile=mobile,
                    )
                    rendered = render_portable_playwright_spec(spec_input)
                    if rendered is not None:
                        portable_specs.append(rendered)
                        portable_inputs.append(spec_input)
        return Inspection(
            page=observation,
            graph=graph,
            mobile=mobile,
            suite=passive_suite(observation, findings) if generate_tests else None,
            portable_specs=portable_specs,
            combined_portable_spec=(
                render_combined_portable_spec(portable_inputs) if portable_inputs else None
            ),
            screenshot_base64=base64.b64encode(screenshot).decode("ascii"),
            requests_used=budget.requests,
            response_bytes=budget.bytes_read,
            blocked=network.blocked,
            limitations=limitations,
            findings=findings,
        )
