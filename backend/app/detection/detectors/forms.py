"""Detector for incorrect form validation.

Two rules are applied, in order of reliability:

1. **Universal rule** — a field declared required (``required`` or
   ``aria-required``) must reject an empty value. If the browser reports the
   empty value as valid, the requirement is declared but not enforced.
2. **Controlled-fixture rule** — when ``expected_valid`` is supplied (only on
   reviewed fixtures where the correct outcome is known) the observed validity
   must match it.

The detector never invents an expectation: when neither rule can decide, the
field is left alone rather than guessed at.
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


class FormValidationDetector(Detector):
    name = "form_validation"
    categories = (BugCategory.form_validation,)

    def detect(self, data: DetectionInput) -> list[BugFinding]:
        findings: list[BugFinding] = []
        for field in data.page.form_fields:
            problem = self._evaluate(field)
            if problem is None:
                continue
            expected, actual, detail = problem
            findings.append(
                make_finding(
                    data=data,
                    category=BugCategory.form_validation,
                    title="Form validation does not match the field's rules",
                    description=(
                        "A field accepted a value it should reject (or rejected one it "
                        "should accept), so the form can be submitted in an invalid "
                        "state."
                    ),
                    key=f"field:{field.id or field.field_type}",
                    severity=Severity.high,
                    confidence=Confidence.high,
                    expected=expected,
                    actual=actual,
                    repro_steps=[
                        ReproductionStep(
                            index=1,
                            action=f"Open {data.page.url}",
                            expected=expected,
                            actual=actual,
                        ),
                        ReproductionStep(
                            index=2,
                            action=f"Submit the form with {field.id or field.field_type} "
                            f"set to a {field.value_kind} value",
                            expected=expected,
                            actual=actual,
                        ),
                    ],
                    evidence=[
                        Evidence(
                            kind="dom",
                            summary="Constraint-validation state of the control",
                            data={
                                "field": field.id or field.field_type,
                                "required": field.required,
                                "value_kind": field.value_kind,
                                "validity_valid": field.validity_valid,
                                "expected_valid": field.expected_valid,
                                "detail": detail,
                            },
                        )
                    ],
                    observations=[detail],
                    remediation=(
                        "Enforce the constraint (required attribute, pattern or custom "
                        "validation) so invalid values are rejected."
                    ),
                )
            )
        return findings

    @staticmethod
    def _evaluate(field) -> tuple[str, str, str] | None:
        # Rule 1: declared-required field accepts an empty value.
        if field.required and field.value_kind == "empty" and field.validity_valid:
            return (
                "The field rejects an empty value because it is required.",
                "An empty value is accepted as valid.",
                "Required field accepts an empty value.",
            )
        # Rule 2: controlled fixture supplies the correct outcome.
        if field.expected_valid is not None and field.validity_valid != field.expected_valid:
            if field.expected_valid:
                return (
                    "The field accepts this value.",
                    "The field rejects a valid value.",
                    "Valid value is rejected by the field.",
                )
            return (
                "The field rejects this value.",
                "The field accepts an invalid value.",
                "Invalid value is accepted by the field.",
            )
        return None
