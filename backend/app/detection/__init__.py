"""Phase 4 advanced bug detection engine.

Public surface:

- :mod:`app.detection.models` — typed finding and signal contracts.
- :mod:`app.detection.engine` — the orchestrator that runs every detector.
- :mod:`app.detection.benchmark` — labelled scoring helpers (precision/recall).

The package is deliberately free of any dependency on the scanner, network or
policy modules so its detection logic can be unit tested in isolation and can
never widen the security surface.
"""

from .engine import DetectionEngine, default_engine
from .models import (
    BugCategory,
    BugFinding,
    Confidence,
    DetectionInput,
    DetectionReport,
    Severity,
    VerificationStatus,
)

__all__ = [
    "BugCategory",
    "BugFinding",
    "Confidence",
    "DetectionEngine",
    "DetectionInput",
    "DetectionReport",
    "Severity",
    "VerificationStatus",
    "default_engine",
]
