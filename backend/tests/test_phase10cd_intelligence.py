"""Phase 10C-10D tests: evidence redaction and portable Playwright export."""

from app.portable_regression import PortableTestSpec, render_portable_playwright_spec
from app.redaction import redact_text, redact_url


def test_redacts_sensitive_query_params_and_bearer_tokens() -> None:
    cleaned = redact_url("https://user:pass@example.com/callback?token=secret123&page=2")
    assert "user" not in cleaned
    assert "pass" not in cleaned
    assert "secret123" not in cleaned
    assert "page=2" in cleaned

    assert redact_text("Authorization: Bearer abc.def.ghi") == "Authorization: Bearer [REDACTED]"


def test_renders_portable_playwright_spec_with_configurable_base_url() -> None:
    code = render_portable_playwright_spec(
        PortableTestSpec(
            finding_id="F-404-SUMMER",
            title="summer offers route returns 200",
            base_url="https://atelier.example",
            path="/summer-offers",
            expected_status=200,
            mobile=True,
        )
    )
    assert "process.env.MIRROR_BASE_URL" in code
    assert "https://atelier.example" in code
    assert "F-404-SUMMER" in code
    assert "width: 390, height: 844" in code


def test_combined_portable_spec_deduplicates_imports_and_skips_unsupported() -> None:
    from app.portable_regression import render_combined_portable_spec

    combined = render_combined_portable_spec(
        [
            PortableTestSpec("F1", "mobile overflow", "https://atelier.example", "/a", category="mobile_overflow", mobile=True),
            PortableTestSpec("F2", "js error", "https://atelier.example", "/b", category="javascript_exception"),
            PortableTestSpec("F3", "unsupported", "https://atelier.example", "/c", category="unknown_category"),
        ]
    )
    assert combined is not None
    assert combined.count('import { test, expect } from "@playwright/test";') == 1
    assert combined.count("const BASE_URL =") == 1
    assert "F1" in combined and "F2" in combined and "F3" not in combined
