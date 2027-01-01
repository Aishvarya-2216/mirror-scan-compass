"""Deadline and privacy-safe timings for a dynamic inspection."""

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Literal

from pydantic import BaseModel
from playwright.async_api import TimeoutError as BrowserTimeout
import httpx

CLEANUP_RESERVE_SECONDS = 2.5


class TimingEntry(BaseModel):
    stage: str
    elapsed_ms: int
    remaining_ms: int
    outcome: Literal["ok", "timeout", "cancelled", "error"]
    transport_failure: Literal["proxy", "connect", "response"] | None = None


# Per-page window for evidence stages when a full scan has no global deadline.
EVIDENCE_WINDOW_SECONDS = 30.0


class ScanTiming:
    def __init__(self, hard_deadline: float | None = None) -> None:
        self.clock = asyncio.get_running_loop().time
        # A full scan has no wall-clock deadline (`None`). Stages still record
        # their elapsed time, and per-stage limits still bound optional evidence.
        self.work_deadline: float | None = (
            hard_deadline - CLEANUP_RESERVE_SECONDS if hard_deadline is not None else None
        )
        self.entries: list[TimingEntry] = []
        self.last_timeout: str | None = None

    def available(self) -> float:
        if self.work_deadline is None:
            return 1e9  # unbounded full scan: finite sentinel
        return max(0.0, self.work_deadline - self.clock())

    @asynccontextmanager
    async def stage(self, name: str, *, limit: float | None = None) -> AsyncIterator[None]:
        started = self.clock()
        outcome: Literal["ok", "timeout", "cancelled", "error"] = "ok"
        failure: Literal["proxy", "connect", "response"] | None = None
        try:
            if limit is None:
                yield
            else:
                until = started + limit
                if self.work_deadline is not None:
                    until = min(self.work_deadline, until)
                if until <= started:
                    raise TimeoutError
                async with asyncio.timeout_at(until):
                    yield
        except (TimeoutError, BrowserTimeout, httpx.TimeoutException):
            outcome = "timeout"
            self.last_timeout = name
            raise
        except asyncio.CancelledError:
            outcome = "cancelled"
            raise
        except (httpx.ProxyError, httpx.ConnectError, httpx.ReadError, httpx.RemoteProtocolError) as exc:
            outcome = "error"
            if isinstance(exc, httpx.ProxyError):
                failure = "proxy"
            elif isinstance(exc, httpx.ConnectError):
                failure = "connect"
            else:
                failure = "response"
            raise
        except Exception:
            outcome = "error"
            raise
        finally:
            item = TimingEntry(
                stage=name, elapsed_ms=round((self.clock() - started) * 1000),
                remaining_ms=round(self.available() * 1000) if self.work_deadline is not None else 0,
                outcome=outcome, transport_failure=failure,
            )
            if len(self.entries) < 96:
                self.entries.append(item)

    def observation_timed_out(self) -> None:
        if self.entries and self.entries[-1].stage == "render_readiness":
            self.entries[-1].outcome = "timeout"
            self.last_timeout = "render_readiness"

    def log(self, outcome: str) -> None:
        # The transport stage category contains no exception texts or addresses.
        summary = {"outcome": outcome, "stages": [item.model_dump(exclude_none=True) for item in self.entries]}
        print("dynamic_scan_timing " + json.dumps(summary, separators=(",", ":")), flush=True)


class EvidenceBudget:
    """Share the remaining page time across selected evidence, reclaiming unused time."""

    def __init__(self, timing: ScanTiming, deadline: float | None, *, screenshot: bool, accessibility: bool) -> None:
        self.timing = timing
        # No wall-clock deadline for a full scan: evidence stages are bounded
        # by their own per-stage shares, not a global scan deadline.
        if deadline is None:
            self.deadline = timing.work_deadline
        elif timing.work_deadline is None:
            self.deadline = deadline
        else:
            self.deadline = min(deadline, timing.work_deadline)
        self.started = timing.clock()
        self.weights = {"page_metadata": 2, "detector_signals": 2}
        if screenshot:
            self.weights["screenshot"] = 3
        if accessibility:
            self.weights["accessibility"] = 5

    def available(self) -> float:
        if self.deadline is None:
            # No global deadline, but each evidence stage still gets a bounded
            # window so a single stalled stage cannot hang the full scan forever.
            # The window is shared across the page's evidence: it shrinks as
            # time is consumed instead of granting a fresh 30s per stage.
            return max(0.0, float(EVIDENCE_WINDOW_SECONDS) - (self.timing.clock() - self.started))
        return max(0, self.deadline - self.timing.clock())

    def stage(self, name: str) -> AbstractAsyncContextManager[None]:
        share = self.weights[name] / sum(self.weights.values())
        self.weights.pop(name)
        return self.timing.stage(name, limit=self.available() * share)

