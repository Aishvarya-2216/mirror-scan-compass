import yaml
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WF = ROOT / ".github" / "workflows"

def load(name):
    return yaml.safe_load((WF / name).read_text(encoding="utf-8"))

def test_production_acceptance_exposes_clean_inputs():
    d = load("production-acceptance.yml")
    inp = d[True]["workflow_dispatch"]["inputs"]
    assert "clean_public" in inp
    assert "clean_api" in inp
    assert inp["clean_public"]["type"] == "boolean"
    assert inp["clean_api"]["type"] == "boolean"
    assert inp["clean_public"].get("default") is False
    assert inp["clean_api"].get("default") is False

def test_production_acceptance_forwards_clean_inputs():
    d = load("production-acceptance.yml")
    bench = d["jobs"]["benchmark"]
    w = bench["with"]
    assert w["clean_public"] == "${{ inputs.clean_public }}"
    assert w["clean_api"] == "${{ inputs.clean_api }}"
    assert w["owner_permission"] == "${{ inputs.owner_permission }}"

def test_production_benchmark_exposes_clean_inputs():
    d = load("production-benchmark.yml")
    # workflow_dispatch
    inp = d[True]["workflow_dispatch"]["inputs"]
    assert "clean_public" in inp and "clean_api" in inp
    # workflow_call
    wc = d[True]["workflow_call"]["inputs"]
    assert "clean_public" in wc and "clean_api" in wc

def test_production_benchmark_forwards_to_release_compat():
    d = load("production-benchmark.yml")
    cp = d["jobs"]["clean-public"]
    assert cp["with"]["clean_public"] is True
    assert cp["with"]["owner_permission"] is False
    ac = d["jobs"]["api-cohort"]
    assert ac["with"]["clean_api"] is True
    assert ac["with"]["owner_permission"] is False

def test_release_compat_manifest_selection():
    d = load("release-compatibility.yml")
    # inputs exist
    wc = d[True]["workflow_call"]["inputs"]
    assert "clean_public" in wc and "clean_api" in wc
    # live job condition allows clean cohorts
    assert "clean_public" in d["jobs"]["live"]["if"]
    assert "clean_api" in d["jobs"]["live"]["if"]

def test_manifest_selection_combinations():
    # Replicate the bash elif chain from release-compatibility.yml
    def select(clean_public, clean_api, expanded_public):
        manifest = "authorized-compatibility.json"
        if clean_public:
            manifest = "authorized-clean-public.json"
        elif clean_api:
            manifest = "authorized-clean-api.json"
        elif expanded_public:
            manifest = "authorized-public-practice.json"
        return manifest
    assert select(True, False, False) == "authorized-clean-public.json"
    assert select(False, True, False) == "authorized-clean-api.json"
    assert select(True, True, False) == "authorized-clean-public.json"
    assert select(False, False, False) == "authorized-compatibility.json"
    assert select(False, False, True) == "authorized-public-practice.json"

def test_clean_manifests_exist():
    assert (ROOT / "deploy" / "benchmark" / "authorized-clean-public.json").is_file()
    assert (ROOT / "deploy" / "benchmark" / "authorized-clean-api.json").is_file()
    import json
    pub = json.loads((ROOT / "deploy" / "benchmark" / "authorized-clean-public.json").read_text())
    api = json.loads((ROOT / "deploy" / "benchmark" / "authorized-clean-api.json").read_text())
    assert all("herokuapp" not in e["url"] and "jsonplaceholder" not in e["url"] for e in pub)
    assert all("httpbin" in e["url"] or "jsonplaceholder" in e["url"] for e in api)
