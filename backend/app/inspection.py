"""A single passive document with a bounded settling window, no interaction."""

import base64
from urllib.parse import urlsplit

from pydantic import BaseModel, Field

from .crawler import internal_links
from .detection.engine import default_engine
from .detection.models import BugFinding, Confidence, DetectionInput, VerificationStatus
from .detection.signals import capture_signals
from .models import PageObservation
from .network import Budget
from .policy import Target
from .scanner import browser_session, observe, open_page


class Inspection(BaseModel):
    page: PageObservation
    screenshot_base64: str
    requests_used: int
    response_bytes: int
    blocked: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    findings: list[BugFinding] = Field(default_factory=list)


def redact_url(raw: str) -> str:
    """Exclude query strings, fragments and userinfo from resource records."""
    try:
        parts = urlsplit(raw)
        return f"{parts.scheme}://{parts.netloc.rsplit('@', 1)[-1]}{parts.path}"
    except ValueError:
        return "invalid resource"


async def inspect_root(target: Target) -> Inspection:
    budget = Budget()
    async with (
        browser_session(target) as browser,
        open_page(browser, target, budget) as (page, network),
    ):
        observation = await observe(page, network, crawl=True, settle_ms=750)
        observation.internal_links = [
            redact_url(url)
            for url in internal_links(target, observation.internal_links)
        ]
        for request in observation.failed_requests:
            request.url = redact_url(request.url)
        signals = await capture_signals(page, observation)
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
        return Inspection(
            page=observation,
            screenshot_base64=base64.b64encode(screenshot).decode("ascii"),
            requests_used=budget.requests,
            response_bytes=budget.bytes_read,
            blocked=network.blocked,
            limitations=limitations,
            findings=findings,
        )
