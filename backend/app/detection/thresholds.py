"""Fixed numeric thresholds used by the detectors.

Keeping them in one module makes the detection behaviour auditable and lets the
tests assert against the same constants the engine uses.
"""

from __future__ import annotations

#: Two interactive boxes must overlap by at least this fraction of the smaller
#: box before we call it an overlap. Values below the threshold are ignored to
#: avoid noise from tightly packed but non-overlapping layouts.
OVERLAP_RATIO = 0.5

#: A page whose horizontal scroll width exceeds the viewport by more than this
#: many CSS pixels is flagged as overflowing on mobile.
MOBILE_OVERFLOW_PX = 1

#: A page that has been "busy" for at least this long without finishing is a
#: suspected stuck-loading state.
STUCK_LOADING_MS = 2500

#: Load durations at or above these thresholds are reported as slow loading.
SLOW_LOADING_SUSPECT_MS = 3000
SLOW_LOADING_CONFIRM_MS = 6000
