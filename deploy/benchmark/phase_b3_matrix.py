"""Summarize public-practice root causes from extracted live benchmark artifacts."""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

POLICY_KINDS = {
    "approval_required",
    "policy_restricted",
    "scanner_limit",
    "non_passive_method",
}


def load_rows(pattern: str) -> list[dict]:
    rows: list[dict] = []
    for path in sorted(Path(".").glob(pattern)):
        rows.extend(json.loads(path.read_text(encoding="utf-8")))
    return rows


def page_classification(page: dict) -> str:
    rendering = page.get("rendering") or {}
    status = page.get("http_status")
    if status and status >= 400 and status not in (403, 407, 429):
        return "target_http_error"
    evidence = rendering.get("resource_evidence") or []
    if rendering.get("disposition") == "policy_restricted" or any(
        item.get("kind") in POLICY_KINDS for item in evidence
    ):
        return "policy_restricted"
    if status and status in (403, 407, 429):
        return "access_denied"
    if rendering.get("content_visible") and rendering.get("status") in {"settled", "partial"}:
        return "rendered_partial"
    return "incomplete"


def attempt_status(row: dict) -> str:
    observation = row.get("observation") or {}
    pages = observation.get("pages") or []
    if row.get("api_status") != 200 or not pages:
        return "failed"
    classifications = [page_classification(page) for page in pages]
    if "policy_restricted" in classifications:
        return "policy_restricted"
    if "target_http_error" in classifications:
        return "target_defect"
    coverage = observation.get("coverage") or {}

    def accessibility_status(page: dict) -> str | None:
        value = page.get("accessibility")
        return value.get("status") if isinstance(value, dict) else value

    if (
        coverage.get("complete")
        and all(
            (page.get("rendering") or {}).get("content_visible")
            and (page.get("rendering") or {}).get("status") in {"settled", "partial"}
            and page.get("screenshot_captured")
            and accessibility_status(page) == "complete"
            for page in pages
        )
    ):
        return "complete"
    return "incomplete"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--artifacts", default="pp*/live.json", help="glob for extracted live.json files")
    args = parser.parse_args()
    rows = load_rows(args.artifacts)
    by_target: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        by_target[row["target"]].append(row)
    print(f"attempts={len(rows)} targets={len(by_target)}")
    for target in sorted(by_target):
        attempts = by_target[target]
        statuses = Counter(attempt_status(row) for row in attempts)
        dispositions = Counter()
        evidence = Counter()
        for row in attempts:
            observation = row.get("observation") or {}
            for page in observation.get("pages") or []:
                rendering = page.get("rendering") or {}
                dispositions[rendering.get("disposition")] += 1
                for item in rendering.get("resource_evidence") or []:
                    evidence[item.get("kind")] += 1
        print(f"\n{target}")
        print(f"  attempts={dict(statuses)}")
        print(f"  dispositions={dict(dispositions)}")
        print(f"  evidence_kinds={dict(evidence)}")
        for row in sorted(attempts, key=lambda item: (item["device"], item["repetition"])):
            observation = row.get("observation") or {}
            coverage = observation.get("coverage") or {}
            print(
                "  "
                f"{row['device']} rep={row['repetition']} api={row.get('api_status')} "
                f"pages={len(observation.get('pages') or [])} "
                f"visited={coverage.get('visited_pages')} "
                f"discovered={coverage.get('discovered_pages')} "
                f"limits={coverage.get('limits')} status={attempt_status(row)}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
