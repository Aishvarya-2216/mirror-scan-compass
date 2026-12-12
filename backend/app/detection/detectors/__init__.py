"""Individual detection modules, gathered behind one factory.

Each detector lives in its own module so it can be tested and evolved without
touching the others. :func:`build_detectors` returns them in a fixed order so a
report is reproducible run to run.
"""

from __future__ import annotations

from ..interface import Detector
from .accessibility import (
    InvisibleFocusDetector,
    KeyboardNavigationDetector,
    MissingAccessibleNameDetector,
)
from .forms import FormValidationDetector
from .javascript import JavaScriptExceptionDetector
from .journey import InterruptedJourneyDetector, RepeatedInteractionDetector
from .layout import MobileOverflowDetector, ObstructedControlDetector, OverlapDetector
from .links import HttpStatusDetector, NetworkFailureDetector
from .loading import SlowLoadingDetector, StuckLoadingDetector

__all__ = [
    "FormValidationDetector",
    "HttpStatusDetector",
    "InterruptedJourneyDetector",
    "InvisibleFocusDetector",
    "JavaScriptExceptionDetector",
    "KeyboardNavigationDetector",
    "MissingAccessibleNameDetector",
    "MobileOverflowDetector",
    "NetworkFailureDetector",
    "ObstructedControlDetector",
    "OverlapDetector",
    "RepeatedInteractionDetector",
    "SlowLoadingDetector",
    "StuckLoadingDetector",
    "build_detectors",
]


def build_detectors() -> list[Detector]:
    """Return one instance of every detector in a stable order."""
    return [
        HttpStatusDetector(),
        NetworkFailureDetector(),
        JavaScriptExceptionDetector(),
        OverlapDetector(),
        ObstructedControlDetector(),
        MobileOverflowDetector(),
        MissingAccessibleNameDetector(),
        KeyboardNavigationDetector(),
        InvisibleFocusDetector(),
        FormValidationDetector(),
        StuckLoadingDetector(),
        SlowLoadingDetector(),
        InterruptedJourneyDetector(),
        RepeatedInteractionDetector(),
    ]
