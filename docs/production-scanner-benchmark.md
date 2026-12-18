# MIRROR production scanner benchmark

The benchmark runs the signed dynamic-egress Compose deployment with the release web, gateway, scanner and proxy images. A disposable fixture service provides HTTPS and controlled DNS on an internal Docker network. Inspections go through the authenticated dynamic scanner API. Chromium, network validation, route discovery, screenshot capture, axe and the detector engine all execute. The regular CI deployment check separately exercises the authenticated gateway and web UI.

Five pinned frameworks run the same ten profiles across 50 distinct controlled origins. Each site is inspected three times with a desktop viewport, a 30-second maximum requested render wait, accessibility enabled, and a three-page crawl at depth two. The suite includes known JavaScript exceptions, broken links, missing accessible names, images without alt text and parser-blocking scripts. Clean profiles exercise immediate rendering, delayed hydration, data-driven rendering, same-origin document redirects and nested query routes. Ground truth lives in `deploy/benchmark/suite.py`.

[Measured production-equivalent Docker results](benchmarks/production-readiness.md)

## Run on an Azure VM

Use a trusted checkout of the commit to validate, with Docker Engine, Docker Compose 2.24.4 or later, Node.js 24, npm and OpenSSL. The command builds disposable images, uses a temporary registry and temporary credentials, and writes a machine-readable result. It needs disk space for the release images and roughly 30 minutes at existing scanner rate limits. Run one Compose project per host because the isolated fixture network uses a fixed test subnet.

```bash
bash deploy/benchmark/validate.sh /tmp/mirror-azure-benchmark/result.json
```

The script removes its disposable containers, networks and volume after the run. Release images remain available on the host. The production registry and running project use independent names. The fixture trust certificate is mounted only in the disposable project. All benchmark targets are controlled, and the fixture network never serves requests from outside that project.

For CI parallelization, pass a zero-based shard and the total shard count as the second and third arguments. Run each shard on its own runner or VM and collect the resulting `result.json` files in separate subdirectories. The GitHub Actions benchmark is available on demand once its workflow is on the default branch.

## Consolidate results

The reporting program requires 150 unique attempts in each supplied phase and refuses mixed revisions, settings or labels within a phase.

```bash
python3 deploy/benchmark/report.py \
  --baseline /tmp/mirror-baseline \
  --candidate /tmp/mirror-azure-benchmark \
  --json benchmark.json \
  --markdown benchmark.md \
  --enforce
```

Omit `--candidate` to publish a standalone baseline. The acceptance gate checks successful scan completion, all-route screenshot availability, confirmed native precision and recall, axe precision and recall, and combined precision and recall. A complete scan requires expected HTTP statuses, the complete route graph, settled rendering, the fixture's ready title, a viewport image and a completed axe audit on every expected route. The percentages apply to the controlled benchmark. They do not establish compatibility with third-party websites or an existing Azure instance.
