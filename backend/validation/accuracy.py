"""Score hand-labelled pages, counting a category once per case, including misses."""

import argparse
import asyncio
import json
import time
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from app.crawler import crawl
from app.policy import Policy, parse_url
from app.regression import generate
from app.readiness import ENTRY_WINDOW_MS

ROOT = Path(__file__).resolve().parents[1] / "fixture" / "validation"


class Handler(SimpleHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path == "/disconnect":
            self.close_connection = True
            return
        if self.path == "/slow.js":
            time.sleep(3.3)
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript")
            self.end_headers()
            return
        super().do_GET()

    def log_message(self, format: str, *args: object) -> None:
        pass


@contextmanager
def serve() -> Iterator[str]:
    from functools import partial

    with ThreadingHTTPServer(
        ("127.0.0.1", 0), partial(Handler, directory=str(ROOT))
    ) as server:
        thread = Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


def score(
    expected: set[tuple[str, str]], seen: set[tuple[str, str]]
) -> dict[str, int | float | None]:
    tp, fp, fn = len(expected & seen), len(seen - expected), len(expected - seen)
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
        "f1": 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else None,
    }


async def measure(*, extended_observation: bool = False) -> dict[str, object]:
    labels = json.loads((ROOT / "labels.json").read_text())
    expected = {
        (name, cat) for name, case in labels.items() for cat in case["expected"]
    }
    confirmed: set[tuple[str, str]] = set()
    suspected: set[tuple[str, str]] = set()
    unsupported = []
    total = 0
    start = time.perf_counter()
    with serve() as origin:
        policy = Policy(frozenset(), origin)
        for name, case in labels.items():
            target = await policy.approve(parse_url(f"{origin}/{name}.html"))
            async with asyncio.timeout(15):
                result = await crawl(
                    target,
                    max_depth=1,
                    max_pages=3,
                    mobile=case["mobile"],
                    probe_focus=True,
                    render_wait_ms=ENTRY_WINDOW_MS,
                    minimum_observation_ms=3_500 if extended_observation else 0,
                )
            if result.limits_reached or not result.pages:
                raise RuntimeError(f"Incomplete benchmark case {name}")
            for bug in result.bugs:
                total += 1
                key = name, bug.category.value
                (confirmed if bug.verification.value == "confirmed" else suspected).add(
                    key
                )
                test = generate(bug)
                if not test.supported:
                    unsupported.append(
                        (name, bug.category.value, test.unsupported_conditions)
                    )
    seen = confirmed | suspected
    categories = sorted({cat for _, cat in expected | seen})
    return {
        "pages": len(labels),
        "extended_observation": extended_observation,
        "elapsed_seconds": round(time.perf_counter() - start, 3),
        "clean": sum(not case["expected"] for case in labels.values()),
        "all": score(expected, seen),
        "confirmed_only": score(expected, confirmed),
        "confirmed": sorted(confirmed),
        "suspected": sorted(suspected),
        "false_positives": sorted(seen - expected),
        "missed": sorted(expected - seen),
        "categories": {
            cat: score(
                {k for k in expected if k[1] == cat}, {k for k in seen if k[1] == cat}
            )
            for cat in categories
        },
        "findings": total,
        "unsupported": unsupported,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extended-observation", action="store_true")
    parser.add_argument("--enforce", action="store_true", help="Require 95% recall and 98% precision, including confirmed-only.")
    args = parser.parse_args()
    metrics = asyncio.run(measure(extended_observation=args.extended_observation))
    print(json.dumps(metrics, indent=2))
    if args.enforce:
        for mode in ("all", "confirmed_only"):
            values = metrics[mode]
            assert isinstance(values, dict)
            if (values["recall"] or 0) < 0.95 or (values["precision"] or 0) < 0.98:
                raise SystemExit(f"{mode}: detection acceptance target missed")
