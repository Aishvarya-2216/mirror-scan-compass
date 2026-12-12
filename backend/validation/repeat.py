"""Run the exact exported specs against both trees, sequentially without retries."""

import asyncio
import json
import os
import subprocess
from collections import defaultdict
from pathlib import Path
from typing import Any

from app.crawler import crawl
from app.demo.api import CASES, _approve
from app.demo.fixtures import site
from app.regression import GeneratedTest, generate
from app.regression.actions import is_executable
from app.regression.export import render_suite

REPEATS = 3


def outcomes(report: dict[str, Any]) -> dict[str, list[str]]:
    """Do not count a worker crash, timeout or navigation error as reproduction."""
    grouped: dict[str, list[str]] = defaultdict(list)

    def visit(suite: dict[str, Any]) -> None:
        for spec in suite.get("specs", []):
            for test in spec["tests"]:
                for result in test["results"]:
                    status = result["status"]
                    if (
                        status == "failed"
                        and "expect(" not in result["error"]["message"]
                    ):
                        status = "error"
                    grouped[spec["title"]].append(status)
        for child in suite.get("suites", []):
            visit(child)

    if report.get("errors"):
        raise RuntimeError(report["errors"])
    visit(report)
    return dict(grouped)


async def measure() -> dict[str, Any]:
    runner = Path(os.environ["MIRROR_TS_RUNNER_DIR"]).resolve()
    live = site()
    live.use("buggy")
    tests: list[GeneratedTest] = []
    for case in CASES:
        target = await _approve(live.origin, case.path)
        async with asyncio.timeout(15):
            result = await crawl(
                target,
                max_depth=case.depth,
                max_pages=10,
                mobile=case.device == "mobile",
            )
        observed = {bug.category for bug in result.bugs}
        if not set(case.expected) <= observed:
            raise RuntimeError(f"Missing labelled finding on {case.path}")
        tests.extend(generate(bug) for bug in result.bugs)
    spec = runner / "mirror-quality.spec.ts"
    spec.write_text(render_suite(tests), encoding="utf-8")
    trees = {}
    generated = sum(test.supported for test in tests)
    try:
        for tree in ("buggy", "corrected"):
            live.use(tree)
            run = await asyncio.to_thread(
                subprocess.run,
                [
                    str(runner / "node_modules/.bin/playwright"),
                    "test",
                    spec.name,
                    "--reporter=json",
                    "--workers=1",
                    "--retries=0",
                    f"--repeat-each={REPEATS}",
                ],
                check=False,
                cwd=runner,
                capture_output=True,
                text=True,
                timeout=480,
                env={**os.environ, "FORCE_COLOR": "0"},
            )
            if not run.stdout:
                raise RuntimeError(run.stderr)
            trees[tree] = outcomes(json.loads(run.stdout))
    finally:
        live.use("buggy")
    buggy, corrected = trees["buggy"], trees["corrected"]
    if not generated or buggy.keys() != corrected.keys() or len(buggy) != generated:
        raise RuntimeError("The runner did not discover the generated suite.")
    if any(len(row) != REPEATS for tree in trees.values() for row in tree.values()):
        raise RuntimeError("Incomplete repetition")
    return {
        "findings": len(tests),
        "generated": generated,
        "unsupported": [t.test_id for t in tests if not t.supported],
        "executable": sum(is_executable(t) for t in tests),
        "reproduced": sum(s == "failed" for row in buggy.values() for s in row),
        "corrected": sum(s == "passed" for row in corrected.values() for s in row),
        "flaky": sum(
            any(len(set(tree[key])) > 1 for tree in trees.values()) for key in buggy
        ),
        "attempts_per_tree": generated * REPEATS,
        "outcomes": trees,
    }


if __name__ == "__main__":
    metrics = asyncio.run(measure())
    print(json.dumps(metrics, indent=2))
    if (
        metrics["flaky"]
        or not metrics["reproduced"]
        == metrics["corrected"]
        == metrics["attempts_per_tree"]
    ):
        raise SystemExit("Review replay discrepancies")
