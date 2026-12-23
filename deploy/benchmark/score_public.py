"""Score a complete desktop/mobile public-practice experiment and retain missing attempts."""

import argparse
import json
from pathlib import Path

from score_live import audit_labelled_urls, format_gate_report, release_gates, score

DEVICES = ("desktop", "mobile")
ROUNDS = (1, 2)


def experiment(manifest, attempts, labels):
    planned = {(entry["url"], device, repetition)
               for entry in manifest for device in DEVICES for repetition in ROUNDS}
    observed = {}
    for attempt in attempts:
        key = (attempt["target"], attempt["device"], attempt["repetition"])
        if key not in planned or key in observed:
            raise ValueError(f"Unexpected or duplicate attempt {key}.")
        observed[key] = attempt
    missing = planned - observed.keys()
    for target, device, repetition in missing:
        observed[target, device, repetition] = {
            "target": target, "device": device, "repetition": repetition, "error": "missing_runner_evidence",
        }
    rows = [observed[key] for key in sorted(observed)]
    metrics = score(rows)
    gates = release_gates(metrics)
    gates["all_planned_attempts_present"] = not missing
    gates["zero_timeouts"] = gates["zero_timeouts"] and not missing
    measured_durations = sum(row.get("duration_ms") is not None for row in rows)
    gates["p95_under_20_seconds"] = gates["p95_under_20_seconds"] and measured_durations == len(planned)
    gates["all_attempts_complete_96_percent"] = metrics["all_complete_scans"]["rate"] >= 0.96
    verified_labels = [label for label in labels if type(label.get("independent_defect")) is bool]
    accuracy = audit_labelled_urls(rows, verified_labels)
    gates["independent_precision_recall_f1_95_percent"] = bool(accuracy and all(
        accuracy[key] is not None and accuracy[key] >= 0.95 for key in ("precision", "recall", "f1")
    ))
    return {
        "planned_attempts": len(planned), "missing_attempts": len(missing), "measured_durations": measured_durations,
        "gates": gates, "metrics": metrics,
        "by_device": {device: score([row for row in rows if row["device"] == device]) for device in DEVICES},
        "independent_accuracy": accuracy, "attempts": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--independent-labels", type=Path, required=True)
    parser.add_argument("--historical-compatibility", type=Path)
    parser.add_argument("--enforce", action="store_true")
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text())
    labels = json.loads(args.independent_labels.read_text())
    attempts = [row for path in sorted(args.results.glob("*/live.json")) for row in json.loads(path.read_text())]
    result = experiment(manifest, attempts, labels)
    historical = []
    if args.historical_compatibility:
        historical = json.loads(args.historical_compatibility.read_text())["after"]["raw"]
    print(json.dumps({
        "manifest": manifest,
        "independent_labels": labels,
        "public_practice": result,
        "historical_compatibility": score(historical) if historical else None,
        "all_recorded_cohorts": score(result["attempts"] + historical) if historical else None,
    }, indent=2))
    if args.enforce and not all(result["gates"].values()):
        import sys
        print(format_gate_report(result["metrics"], result["gates"], result["attempts"]), file=sys.stderr)
    return int(args.enforce and not all(result["gates"].values()))


if __name__ == "__main__":
    raise SystemExit(main())
