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


class ScanTiming:
    def __init__(self, hard_deadline: float) -> None:
        self.clock = asyncio.get_running_loop().time
        self.work_deadline = hard_deadline - CLEANUP_RESERVE_SECONDS
        self.entries: list[TimingEntry] = []
        self.last_timeout: str | None = None

    def available(self) -> float:
        return max(0.0, self.work_deadline - self.clock())

    @asynccontextmanager
    async def stage(self, name: str, *, limit: float | None = None) -> AsyncIterator[None]:
        started = self.clock()
        outcome: Literal["ok", "timeout", "cancelled", "error"] = "ok"
        try:
            if limit is None:
                yield
            else:
                until = min(self.work_deadline, started + limit)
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
        except Exception:
            outcome = "error"
            raise
        finally:
            item = TimingEntry(
                stage=name, elapsed_ms=round((self.clock() - started) * 1000),
                remaining_ms=round(self.available() * 1000), outcome=outcome,
            )
            if len(self.entries) < 96:
                self.entries.append(item)

    def observation_timed_out(self) -> None:
        if self.entries and self.entries[-1].stage == "render_readiness":
            self.entries[-1].outcome = "timeout"
            self.last_timeout = "render_readiness"

    def log(self, outcome: str) -> None:
        # Only server-defined stages and numeric durations are logged. No URLs,
        # errors, registry identifiers, credentials, or dependency destinations.
        summary = {"outcome": outcome, "stages": [item.model_dump() for item in self.entries]}
        print("dynamic_scan_timing " + json.dumps(summary, separators=(",", ":")), flush=True)


class EvidenceBudget:
    """Share the remaining page time across selected evidence, reclaiming unused time."""

    def __init__(self, timing: ScanTiming, deadline: float, *, screenshot: bool, accessibility: bool) -> None:
        self.timing = timing
        self.deadline = min(deadline, timing.work_deadline)
        self.weights = {"page_metadata": 2, "detector_signals": 2}
        if screenshot:
            self.weights["screenshot"] = 3
        if accessibility:
            self.weights["accessibility"] = 5

    def available(self) -> float:
        return max(0, self.deadline - self.timing.clock())

    def stage(self, name: str) -> AbstractAsyncContextManager[None]:
        share = self.weights[name] / sum(self.weights.values())
        self.weights.pop(name)
        return self.timing.stage(name, limit=self.available() * share)
