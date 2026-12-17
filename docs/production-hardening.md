# Production engineering review

The baseline for this branch is `2c737ac`, the merge of PR #17. The previous
timeout repair is already present. Review included the recent scan and timeout
commits, browser request path, registry and verification logic, private gateway,
release scripts, Compose overlays, Pages build and CI workflows.

| Finding | Change |
| --- | --- |
| Automatic rollback combined earlier images with the configuration in the candidate checkout. | The stack loads the Compose definitions from the selected Git commit and uses the original project directory for its existing mounts, environment and registry volume. The release records state only after health and smoke checks succeed. |
| A dynamic release checked container health without checking that the proxy actually enforced default denial. | Container readiness and the dynamic API check the proxy's HTTP response to an unsigned request. Dynamic upgrades run the no-target proxy smoke before they record the new state. |
| A relay could continue after the grant's expiry. An HTTP origin that had not sent headers could hold a proxy slot after the scanner disconnected. | The proxy bounds admitted connections by the signed expiry and closes their peers on disconnect. Late requests can renew only the exact already-approved, DNS-pinned scope while the scan's original limits still apply. |
| Revoking a legacy approval blocked the final report while the active scan could continue running. | Revocation now cancels the active legacy inspection, as dynamic revocation already did. |
| A cloud launch outside Compose could silently put registry data in temporary storage if the cloud state directory was unavailable. | The cloud scanner defaults to the persistent state path. Startup surfaces an unavailable store. |
| Availability wording implied a website was reachable. Paused status could look immediate and partial coverage could look complete. | The private UI distinguishes scanner availability from target reachability, shows elapsed time, labels requested pauses, and calls out partial coverage at completion. |
| The private HTTPS setup did not verify whether the same endpoint already allowed Funnel. | The setup checks the active Tailscale Serve configuration before and after configuring the private endpoint. It refuses an endpoint with Funnel enabled. |

## Supported and limited behavior

Public passive scanning uses an explicit permission confirmation. It can
render JavaScript and discover same-origin document and public hash routes
within bounded crawl limits. Cross-origin assets require exact HTTPS approvals.
Linked images and assets can influence certainty, and reports show when a
policy block or a deadline limited the evidence. Repeat checks and expiry,
revocation, DNS TXT and HTTPS verification remain subject to the registry and
egress rules.

A WebSocket upgrade changes the evidence and policy model. A long-lived
connection would need per-connection authorization and limits, reviewed message
semantics, a revocation path and an isolation review. This release reports
WebSocket-dependent checks as unsupported. Streamlit sites that require such
a connection provide only their HTTP-rendered evidence. Public scanning does
not authenticate or submit forms. The static Pages demonstration uses bundled
fixtures separately from the private service.

## Verification and operator handoff

Use the CI run attached to the PR for results from the backend and frontend
suites, the labelled fixture benchmark, the isolated signed-proxy Docker test,
and the private mobile workflow. The Docker test uses a controlled TLS server
and controlled DNS responses. It exercises real proxy transport and DNS
validation without sending requests to third-party target sites. The release
script fixture uses a temporary repository and simulated Docker and Tailscale
commands to verify the rollback and private Serve guards.

Run the exact [Azure release procedure](deployment.md#release-a-reviewed-commit)
after reviewing the merged commit. Use the [live smoke](deployment.md#verify-the-running-release)
only after confirming the target owner has authorized the exact URL. The
[recovery procedure](recovery.md#restore-a-previous-managed-release) uses the
recorded release and mode. Azure runtime and public-owner validation are
separate from the repository checks.
