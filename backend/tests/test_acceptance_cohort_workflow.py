"""Regression tests for the production acceptance cohort gating in workflows.

Covers the post-merge acceptance-summary defects:

- No `${{ inputs.* }}` interpolation inside `run:` scripts (Semgrep
  run-shell-injection); inputs are passed through step env instead.
- Legacy controlled shard artifacts are only required for the legacy
  benchmark, never for a clean-only (clean_public / clean_api) run.
- Public-practice artifacts are only required when public_benchmark is on.
- Clean artifacts are required when their cohort is selected.
- Lighthouse and security gating stay mandatory.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"
EXPRESSION = re.compile(r"\$\{\{\s*([^}]+?)\s*\}\}")


def load(name: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def steps_by_name(workflow: dict, job: str) -> dict[str, dict]:
    return {
        step.get("name", f"step-{index}"): step
        for index, step in enumerate(workflow["jobs"][job]["steps"])
    }


def walk(value, location=""):
    if isinstance(value, dict):
        for key, item in value.items():
            yield from walk(item, f"{location}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from walk(item, f"{location}[{index}]")
    else:
        yield location, value


def run_scripts(workflow: dict):
    for location, value in walk(workflow):
        if location.endswith(".run") and isinstance(value, str):
            yield location, value


# ---------------------------------------------------------------------------
# Semgrep: run-shell-injection
# ---------------------------------------------------------------------------


UNTRUSTED = re.compile(
    r"\$\{\{\s*([^}]*?\b(?:inputs|github\.event\.|github\.ref\b|github\.head_ref\b|"
    r"github\.base_ref\b|github\.ref_name\b|github\.event\.inputs)\b)"
)


def test_no_workflow_interpolates_expressions_into_run_scripts():
    """No untrusted expression may be interpolated into a `run:` script.

    Semgrep's yaml.github-actions.security.run-shell-injection rule flags
    `inputs`, `github.ref`, `github.head_ref`, `github.base_ref`,
    `github.ref_name` and `github.event.*` interpolated directly inside a
    `run:` script (production-acceptance.yml was flagged for `${{ inputs.* }}`).
    Inputs must be passed through step-level env and referenced as quoted
    shell variables instead.
    """
    offenders = []
    for path in WORKFLOWS.glob("*.yml"):
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
        for location, script in run_scripts(document):
            for match in EXPRESSION.finditer(script):
                if UNTRUSTED.search(match.group(0)):
                    offenders.append(f"{path.name}{location}: {match.group(0)}")
    assert offenders == [], "\n".join(offenders)


def test_production_acceptance_has_no_inputs_in_run_scripts():
    workflow = load("production-acceptance.yml")
    for location, script in run_scripts(workflow):
        assert "inputs." not in script, f"{location}: {script}"


def test_production_acceptance_uses_env_for_inputs():
    workflow = load("production-acceptance.yml")
    summary_env = workflow["jobs"]["acceptance-summary"]["env"]
    for name in (
        "owner_permission",
        "public_benchmark",
        "public_target",
        "clean_public",
        "clean_api",
    ):
        assert f"inputs.{name}" in summary_env[name.upper()]

    steps = steps_by_name(workflow, "acceptance-summary")
    # The pre-run summary reads quoted shell variables, not interpolated inputs.
    pre_run = steps["Pre-run summary"]["run"]
    assert 'echo "clean_public: $CLEAN_PUBLIC"' in pre_run
    assert 'echo "clean_api: $CLEAN_API"' in pre_run
    assert "inputs." not in pre_run
    # Evaluator invocation is driven by the cohort flags.
    evaluate = steps["Evaluate acceptance gates"]["run"]
    assert "--public-benchmark" in evaluate
    assert "--clean-public" in evaluate
    assert "--clean-api" in evaluate
    assert "--owner-permission" in evaluate


# ---------------------------------------------------------------------------
# Artifact gating per cohort
# ---------------------------------------------------------------------------


def test_production_acceptance_shard_downloads_are_cohort_gated():
    workflow = load("production-acceptance.yml")
    steps = steps_by_name(workflow, "acceptance-summary")

    controlled = steps["Download controlled shard artifacts"]["if"]
    assert "inputs.public_benchmark" in controlled
    assert "inputs.owner_permission" in controlled
    assert "inputs.clean_public" in controlled
    assert "inputs.clean_api" in controlled
    # A clean-only selection must skip the legacy shards.
    assert "!(inputs.clean_public || inputs.clean_api)" in controlled

    practice = steps["Download public practice artifacts"]["if"]
    assert practice.strip() == "inputs.public_benchmark && inputs.public_target == ''"

    # Clean cohort artifacts are still downloaded when their cohort is chosen.
    assert steps["Download clean public cohort artifacts"]["if"] == "inputs.clean_public"
    assert steps["Download clean API cohort artifacts"]["if"] == "inputs.clean_api"


def test_production_acceptance_provenance_is_cohort_gated():
    workflow = load("production-acceptance.yml")
    provenance = steps_by_name(workflow, "acceptance-summary")[
        "Validate artifact provenance"
    ]["run"]

    # Legacy shards are required only under the legacy selection.
    assert 'if [ "$legacy" = "true" ]; then' in provenance
    assert "Missing controlled shard artifact" in provenance
    # Public practice is only checked when public_benchmark is enabled.
    assert 'if [ "$PUBLIC_BENCHMARK" = "true" ]; then' in provenance
    assert "Missing public practice artifact" in provenance
    # Clean cohorts are required when selected.
    assert 'if [ "$CLEAN_PUBLIC" = "true" ]; then' in provenance
    assert "Missing clean public cohort artifact" in provenance
    assert 'if [ "$CLEAN_API" = "true" ]; then' in provenance
    assert "Missing clean API cohort artifact" in provenance
    # Lighthouse stays mandatory in every cohort selection.
    assert "Missing Lighthouse" in provenance


def test_production_acceptance_public_benchmark_not_required_for_clean_only():
    workflow = load("production-acceptance.yml")
    evaluate = steps_by_name(workflow, "acceptance-summary")[
        "Evaluate acceptance gates"
    ]["run"]
    assert "clean_only=false" in evaluate
    assert (
        'if [ "$PUBLIC_BENCHMARK" != "true" ] && [ "$clean_only" = "false" ]; then'
        in evaluate
    )
    # The mandatory job gate still covers backend, security and lighthouse.
    job_results = steps_by_name(workflow, "acceptance-summary")[
        "Evaluate acceptance gates"
    ]
    env = job_results["env"]
    for name in ("BACKEND_RESULT", "SECURITY_RESULT", "LIGHTHOUSE_RESULT", "BENCHMARK_RESULT"):
        assert name in env
    assert 'for pair in "backend:$BACKEND_RESULT" "security:$SECURITY_RESULT"' in evaluate
    assert '"lighthouse:$LIGHTHOUSE_RESULT"' in evaluate


def test_api_cohort_does_not_require_public_benchmark():
    workflow = load("production-benchmark.yml")
    api_cohort = workflow["jobs"]["api-cohort"]
    assert "inputs.clean_api" in api_cohort["if"]
    assert "inputs.public_benchmark" not in api_cohort["if"]

    clean_public = workflow["jobs"]["clean-public"]
    assert "inputs.clean_public" in clean_public["if"]


def test_controlled_browser_shards_not_required_for_clean_only():
    workflow = load("production-benchmark.yml")
    browser = workflow["jobs"]["browser"]
    assert "inputs.clean_public" in browser["if"]
    assert "inputs.clean_api" in browser["if"]
    assert "inputs.public_benchmark" in browser["if"]
    assert "inputs.owner_permission" in browser["if"]


def test_clean_public_and_clean_api_are_independent_jobs():
    workflow = load("production-benchmark.yml")
    clean_public = workflow["jobs"]["clean-public"]["with"]
    api_cohort = workflow["jobs"]["api-cohort"]["with"]
    # Each cohort selects only its own manifest.
    assert clean_public["owner_permission"] is False
    assert clean_public.get("expanded_public") in (None, False)
    assert api_cohort["owner_permission"] is False
    assert api_cohort.get("expanded_public") in (None, False)# ---------------------------------------------------------------------------
# Dependency declaration consistency
# ---------------------------------------------------------------------------


def _pins(path: Path) -> dict[str, str]:
    pins: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        entry = line.strip()
        if not entry or entry.startswith("#"):
            continue
        name, _, version = entry.partition("==")
        pins[name.lower()] = version
    return pins


def test_runtime_requirement_pins_match_test_requirements():
    """requirements-cloud.txt must not drift from requirements.txt.

    The cloud image installs requirements-cloud.txt with --no-deps, so a stale
    pin there shipped a vulnerable dnspython (2.8.0) while the audited
    requirements.txt already pinned 2.9.2.  Every shared package must match.
    """
    backend = ROOT / "backend"
    cloud = _pins(backend / "requirements-cloud.txt")
    full = _pins(backend / "requirements.txt")
    shared = sorted(set(cloud) & set(full))
    assert shared, "expected shared runtime packages"
    mismatches = {
        name: (cloud[name], full[name])
        for name in shared
        if cloud[name] != full[name]
    }
    assert mismatches == {}, f"version drift between requirement files: {mismatches}"


def test_test_requirements_declare_pyyaml():
    """The workflow propagation tests import yaml; PyYAML must be declared."""
    full = _pins(ROOT / "backend" / "requirements.txt")
    assert "pyyaml" in full