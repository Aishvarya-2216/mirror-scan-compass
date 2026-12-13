# Validation record and acceptance procedure

## Release gate

External testing is blocked. At preparation time main was `16e0ae2` (Phase 7). The private stack and deployment preparation are pending review in #9 and #10. There is no verified deployment URL, cloud account, HTTPS session, production approval or independently confirmed owner scope. No external site, including BrainDrainAI, was contacted by a scanner. Do not treat this document or the intended target list as permission.

The Linux checks exercise disposable PR containers. [Phase 8A CI](https://github.com/Aishvarya-2216/mirror-scan-compass/actions/runs/49063937096/job/150921814874) ran Chromium 160.0.8195.19 as UID 10001 with its sandbox enabled. The controlled index returned HTTP 200, supplied a link to /missing.html and produced a PNG. The 390 × 844 emulated browser signed in, created and removed a pending registration, and displayed the reviewed broken-link finding and screenshot. Scanner cgroup memory was 47,562,752 bytes idle and peaked at 252,739,584 bytes for this run. Summing Chromium RSS counted shared memory repeatedly (488.1 MiB across seven processes). These are observations from one short fixture run, never a production sizing guarantee.

The first Chromium sandbox failure came from Docker filtering a system call needed inside the browser's own user namespace. The revised profile leaves the parent with zero capabilities. The browser driver on the hosted Ubuntu runner could not launch with its sandbox either. It now runs in a separate instance of the tested non-root image sharing only the gateway's network namespace. The smoke test was corrected to use the actual reviewed /index.html. Ephemeral runner credentials are masked.

## Controlled CI measurements on e5ca4d2 before the delayed exception fix

[CI run](https://github.com/Aishvarya-2216/mirror-scan-compass/actions/runs/49064173446) passed. The backend ran 301 tests plus 11 demonstration tests. All 139 frontend tests, both type checks, production builds and Linux container checks passed. All six personas are tested on controlled journeys. No physical phone was used.

The [Linux smoke test](https://github.com/Aishvarya-2216/mirror-scan-compass/actions/runs/49064173446/job/150922503950) launched sandboxed Chromium 160.0.8195.19 as UID 10001. It checked a real HTTP 200 and PNG, rejected overlapping work with HTTP 429 and accepted the next scan. A separate network-disabled container used an in-memory origin to verify approval and revocation, mobile overflow, delayed rendering, graph discovery and generation. The production client verified login, pending denial, copy, download, replay, history and cancellation.

| Controlled measurement | Observed value |
| --- | --- |
| Browser startup / through cleanup | 443.1 / 605.9 ms |
| Two demo responses | 675.7 and 618.0 ms |
| Response / decoded screenshot | 22,542 / 13,035 bytes per scan |
| Scanner cgroup idle / peak | 45.8 / 246.2 MiB |
| Highest CPU sample, approximately 100 ms | 177.9% of one core including probe. Short windows may span more than one CPU quota period. |

[Eight generated tests](https://github.com/Aishvarya-2216/mirror-scan-compass/actions/runs/49064173446/job/150922503752) each failed three times on the buggy fixtures and passed three times after correction. No flaky tests were observed. The separate local 20-page labelled detection benchmark found 13 of 14 expected categories across cases, with zero false positives and a delayed JavaScript exception missed at 2.5 seconds. These figures apply only to those fixtures. Cloud VM startup, external compatibility and public TLS remain unmeasured.

### Passive inspection follow-up

The 20-page labelled evaluator uses the existing fast crawler. Its results above include suspected findings and exclude any later passive follow-up. On the controlled [delayed update page](../backend/fixture/validation/async.html), the initial passive run returned HTTP 200 with no exception because observation ended after 750 ms. A separate passive inspection under the same 15-second deadline now waits up to three seconds after load. Its regression test observed exactly one exception, `Late update failed`. It did not generate a test that would embed the page's arbitrary error text. This change leaves the crawler timing unchanged. Errors after the window can still be missed.

The [controlled phone fixture](../backend/fixture/validation/phone.html) returned HTTP 200. Its 850 px article made the document 468 px wider than the 390 px mobile viewport. [View the original 390 × 844 PNG](phase8c-phone.png). The screenshot alone does not establish overflow. The measured document widths provide that evidence. This excerpt comes from the generated Playwright test. Its temporary loopback address has been omitted.

```ts
test.use({ viewport: { width: 390, height: 844 } });
// After navigation to the reviewed fixture
expect(await page.evaluate(() => {
  const doc = document.documentElement;
  return Math.max(0, doc.scrollWidth - doc.clientWidth);
})).toBeLessThanOrEqual(1);
```

This example was generated from a fixture. No external website replay was performed.

## Reading the checks

* **Private Linux deployment** builds both production images, waits for all three health probes and confirms the only published port is on loopback. It checks credentials and API rejection, quotas and the controlled browser. A concurrent pair must produce HTTP 200 and HTTP 429, then a sequential scan must succeed. The probe measures launch through Playwright's browser connection, time through cleanup, demo response latency, JSON and decoded PNG size. CPU is the largest sampled cgroup usage delta over roughly 100 ms divided by elapsed time. 100% represents one core. The scanner cgroup includes the in-container diagnostic process. It excludes the separate client and web services. Memory peak comes from cgroup v2. VM cold start, internet latency and production load are unmeasured.
* **Synthetic approval** runs with Docker networking disabled. A reserved example hostname uses a test resolver and in-memory HTTP transport. The real API must refuse the request before approval and after revocation. The test supplies a short-lived independent grant, checks the selected address and TLS hostname passed to the transport, and serves a delayed script and intentional mobile overflow. It cannot verify public DNS, TLS negotiation or the production firewall.
* **Production UI** uses phone emulation and desktop Chromium against the gateway. It checks sign-in, site registration and rejection, the fixture graph, filters, screenshot, exported test, clipboard, reviewed replay, history and cancellation. The previous desktop and mobile CI flows remain. No physical phone was used.
* **Backend tests** retains all six controlled personas, the local labelled benchmarks, timeout cleanup, blocked methods, origin and address checks, repeat execution and the exported TypeScript suite. Read the exact run's logs for measurements. A test failure is a release blocker.

## Compatibility evidence

| Target type | Classification | Scope |
| --- | --- | --- |
| Static HTML with same-origin resources | Verified supported | Controlled fixtures only, including real navigation, 404 responses, JavaScript and screenshots. |
| Responsive pages | Verified supported | Controlled 390 × 844 overflow and corrected case. This is emulation. |
| React as a scan target | Not tested | The React gateway is a tested client. Its use does not validate scanning arbitrary React sites. |
| Next.js | Not tested | No independently approved example. |
| Client-rendered SPA | Partially supported | Same-origin scripted DOM changes can be seen. No route traversal, signed-in state or promise that hydration has ended after three seconds. |
| Streamlit | Not tested | BrainDrainAI is untested. Its interactive WebSocket session is unsupported. |
| Third-party assets | Partially supported | Initial same-origin document only. Cross-origin assets are blocked and may change layout or behavior. |
| Redirected pages | Unsupported | All redirects are refused. A destination requires separate review. |
| Authenticated targets | Unsupported | Gateway credentials never authorize a login to a target. No cookie forwarding. |
| WebSocket-dependent workflows | Unsupported | No outbound socket session. An HTTP shell cannot establish application success. |

## Manual acceptance after release review

1. Verify reviewed main includes the private stack and release configuration, CI is green, the [deployment procedure](phase8b.md) passed on the actual host, and the private HTTPS URL is known. Record release SHA, time, region, architecture, cold startup, memory and CPU quotas. Keep the operator log private.
2. Test unauthenticated denial, sign in on desktop and phone, and run the demonstration before adding a website. Select broken-link and inspect the edge to the missing document. The controlled example is a 404 where an HTTP success was expected. Open the start screenshot. Search for the issue, copy and download the generated test, check its URL against the observed page, and replay only the reviewed trees. Verify the session dashboard and cancellation. Exercise each of the six journeys only on these fixtures.
3. Obtain independent written permission for each exact HTTPS origin, root, permitted GET/HEAD resources, viewport, date window, owner identity and retention. The intended BrainDrainAI homepage is https://braindrainn.streamlit.app/. CodeSaviour, any portfolio projects and MIRROR itself still need exact approved deployment addresses and permission. Do not substitute other sites. No external interaction, authenticated state, persona journey, crawling beyond the homepage or replay is authorized by this procedure.
4. Register the bare origin in **Live scan** and confirm inspection stays disabled. Apply the [operator review](phase8a.md). Verify ingress and egress policy independently and check that both the grant and approval reference are current. Select one approved origin and start a single passive inspection. Additional mobile checks require separate scope. Stop if DNS changes, approval expires or restrictions would need loosening. Revoke, refresh and verify denial.
5. Record the actual status, elapsed time, screenshot, graph, visited count, exceptions, failed requests, policy blocks, layout and accessibility evidence. Separate suspected issues and incomplete rendering from defects confirmed by direct observation. Manually compare rendered content and link targets with the owner's expected behavior. Unvisited links have no proven HTTP status. A blocked WebSocket or empty shell is an inspection limitation. Mark unknowns explicitly. Do not estimate recall without independently labelled defects.
6. For eligible findings inspect each generated assertion, check for secrets, test syntax without executing the code, and record all unsupported findings. Never replay a downloaded spec against an external site. Keep evidence private. Live reports disappear on leaving the view. The separately protected manual job stores only encrypted observations and does not prove that the deployed flow works.
7. Report actual exceptions, missing coverage and policy limitations. Do not publish a readiness or external accuracy claim until the gated run and manual review are complete.
