"""Compare the same demo report across revisions. Run with backend on PYTHONPATH."""

import asyncio
import gc
import json
import statistics
import time
import tracemalloc

from pydantic import BaseModel

from app.demo.api import DemoRunRequest, demo_regression, demo_scan


async def measure():
    body = DemoRunRequest(max_depth=2, max_pages=10, include_screenshot=True)
    if "include_regression" in DemoRunRequest.model_fields:
        body.include_regression = True
    samples = []
    for i in range(6):
        gc.collect()
        tracemalloc.start()
        start = time.perf_counter()
        scan = await demo_scan(body)
        responses: list[BaseModel] = [scan]
        suite = getattr(scan, "suite", None)
        if suite is None:
            regression = await demo_regression(body)
            suite = regression.suite
            responses.append(regression)
        size = sum(len(item.model_dump_json().encode()) for item in responses)
        elapsed = (time.perf_counter() - start) * 1000
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        assert scan.screenshot_base64 and scan.crawl.bugs and suite.generated
        row = dict(
            ms=round(elapsed, 1),
            response_bytes=size,
            python_peak_bytes=peak,
            pages=len(scan.crawl.pages),
            bugs=len(scan.crawl.bugs),
            tests=suite.generated,
        )
        if i:
            samples.append(row)
    print(
        json.dumps(
            dict(
                samples=samples,
                medians={
                    key: statistics.median(row[key] for row in samples)
                    for key in samples[0]
                },
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    asyncio.run(measure())
