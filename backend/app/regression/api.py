"""Request/response contracts and orchestration for the local regression endpoint.

This is the only FastAPI-facing part of the regression package. It is kept
separate from ``app.main`` so the endpoint can be documented and tested on its
own, and so the orchestration (``build_suite``) stays a plain function that is
easy to call from a test without going through HTTP.

The endpoint is local-only for the same reasons every other MIRROR endpoint is:
it drives a real browser against an approved origin.
"""

from __future__ import annotations

from typing import Iterable

from pydantic import BaseModel, ConfigDict, Field

from ..detection.models import BugFinding
from ..models import MAX_DEPTH, MAX_PAGES, ScanRequest
from .export import render_suite, render_unsupported_json
from .generator import generate_report
from .models import GeneratedTest


class RegressionRequest(ScanRequest):
    """Same guard rails as a crawl: one approved origin, bounded traversal."""

    max_depth: int = Field(default=1, ge=0, le=MAX_DEPTH)
    max_pages: int = Field(default=10, ge=1, le=MAX_PAGES)


class RegressionSuite(BaseModel):
    """The generated tests for one target, plus ready-to-download exports."""

    model_config = ConfigDict(extra="forbid")

    target_url: str = ""
    tests: list[GeneratedTest] = Field(default_factory=list)
    generated: int = 0
    unsupported: int = 0
    duration_ms: int = 0
    #: a complete ``@playwright/test`` TypeScript file for every supported test
    playwright_source: str = ""
    #: JSON listing the findings that could not be turned into a test, and why
    unsupported_json: str = ""


def build_suite(findings: Iterable[BugFinding], target_url: str = "") -> RegressionSuite:
    """Turn detected findings into a :class:`RegressionSuite`."""
    report = generate_report(list(findings), target_url)
    return RegressionSuite(
        target_url=target_url,
        tests=report.tests,
        generated=len(report.generated),
        unsupported=len(report.unsupported),
        duration_ms=report.duration_ms,
        playwright_source=render_suite(report.tests),
        unsupported_json=render_unsupported_json(report.tests),
    )
