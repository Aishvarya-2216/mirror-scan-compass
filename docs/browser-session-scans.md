# Browser session scans

| Mode | Authorization | Session scope |
| --- | --- | --- |
| Passive Scan | Confirm permission for this scan | Anonymous GET and HEAD. Cookies and browser authorization headers are stripped. |
| Real Browser Scan | Confirm permission and first-party session consent for the registered HTTPS website | Chromium runs the page and fetches same-origin reads. An in-memory cookie jar accepts first-party server cookies and preserves them across pages in this inspection. |
| Authenticated Scan | Confirm permission and session consent for an HTTPS registration with current ownership verification. The operator provisions an expiring test session and explicitly lists the reviewed read requests. | The same private cookie jar starts with the test session. It forwards cookies only to the exact registered origin, matching cookie paths, and exact approved request paths and query strings. |

All three modes use the existing Chromium sandbox, intercepted egress, DNS pins and signed proxy. Public approved dependency assets remain credential-free. Cross-origin API calls, redirects to a different document origin, additional browser documents and WebSocket connections remain subject to the existing isolation policy. The browser modes accept GET and HEAD. Both browser session modes support first-party HTTP cookie sessions. Applications that require JavaScript-readable session storage, cross-origin login, or further session creation require a separate reviewed adapter. Browser-generated authorization headers remain outside the reviewed transport.

In **Crawl limits**, set the initial page limit and up to four automatic continuation pages. The scanner consumes discovered routes in breadth-first order within one scan, with up to eight total pages, the chosen depth, the existing request and byte caps, and one coordinated deadline. It preserves routes left by the deadline or budget in the graph. Passive scans can still be resumed manually. Browser sessions live only within one inspection and cannot generate portable regression tests.

## Clerk development bootstrap review

The public Clerk JavaScript 5.128.3 bundle calls a bodyless POST to `/dev_browser` on the development Frontend API. It reads the returned `id` into its development-browser JWT state, writes browser cookies, and can decorate subsequent Frontend API URLs and process `Clerk-Db-Jwt` response headers. This is session initialization. The public client code does not establish which records the hosted service creates, persists or revokes. The current scanner blocks the real POST in every mode. It also blocks cross-origin API session traffic, including credential-bearing dependency requests. [Versioned Clerk package](https://www.npmjs.com/package/@clerk/clerk-js/v/5.128.3)

Use this review record for a future isolated development instance. The fields define the intended review scope. Keep the activation disabled until the isolated test and explicit approval are complete.

```json
{
  "enabled": false,
  "registered_site_origin": "https://owned-staging.example",
  "isolated_frontend_api_origin": "https://replace-with-the-exact-development-origin.clerk.accounts.dev",
  "method": "POST",
  "path": "/v1/dev_browser",
  "request_body": "empty",
  "max_invocations_per_scan": 1,
  "redirects": false,
  "retries": false,
  "authorization_expires_at": "set-an-explicit-expiry",
  "subsequent_credential_requests": []
}
```

Replace the placeholders and validate the disabled record from the backend directory with `python -m app.clerk_bootstrap /path/to/clerk-bootstrap-review.json`. Validation checks the exact HTTPS origins, method, path, expiry and one-attempt limit. It makes no requests and accepts only a disabled record. The scanner identifies a refused bootstrap attempt on an individually approved Clerk development origin in Resource evidence. That origin's public asset approval conveys no session authorization.

The offline Chromium regression exercises the missing transition end to end. A simulated provider issues one synthetic development-browser identity, allows an exact follow-up read, and rejects a second bootstrap. The test verifies that a signed-out application hydrates successfully while Chromium is offline. The fixture confirms the client-side flow. An isolated Clerk Development instance is still required to verify provider-side creation, expiration and revocation.

1. In the [Clerk Dashboard](https://dashboard.clerk.com/), create a separate application for a disposable staging site. Use its **Development** instance. Confirm that the publishable key is the development key, the Frontend API origin belongs to that instance, and the application has no production accounts or integrations.
2. Configure the staging frontend with that instance’s publishable key and the application’s exact staging sign-in and callback URLs. Store any server-side Clerk secret in the staging application’s secret store. MIRROR needs neither that secret nor a Clerk account password.
3. Create a disposable test identity containing synthetic data. Sign in using the normal staging UI in a throwaway browser profile. For Authenticated Scan, export only the exact first-party cookie names and paths needed by the staging application. Copy no provider-wide cookies or real-user sessions.
4. Authorize the individual staging origin, the exact development Frontend API origin and the one bootstrap operation in writing. In the disposable instance, observe a fresh signed-out browser’s request and response, the exact query fields, the created cookies and their expiry, and the provider audit trail. Verify separately which objects the provider created, whether it created a sign-in or account, whether the temporary browser identity can be revoked, and which follow-up URLs carry that identity. Render reports and stored diagnostics must redact identifiers and credentials.

## Provision a disposable test session

Use evidence-only test accounts with synthetic data. A private report may include the application data the test account can see. Verify the staging registration first and copy its registry ID. Create a private JSON file outside the checkout with `umask 077`. Use a UTC expiry within one hour and at or before the upstream cookie expiry. Short-lived cookies may require provisioning immediately before the scan.

```json
{
  "origin": "https://owned-staging.example",
  "expires_at": "replace-with-the-actual-UTC-expiry",
  "reviewed_requests": ["/staging", "/api/test-inventory"],
  "cookies": [{"name": "replace-with-the-first-party-cookie-name", "value": "replace-locally", "path": "/"}]
}
```

Use exact canonical paths and query strings for the documents and first-party assets or data reads inspected with the test session. Include no logout, mutation or action URLs. Discovery still reports a route that the authenticated profile blocks.

Install the profile into the scanner’s private state volume on the reviewed staging deployment. Run from the MIRROR checkout with the file and the registration ID set as shell variables.

```bash
bash deploy/stack.sh exec -T scanner sh -ceu '
  case "$1" in ""|*[!0-9a-f]*) exit 2 ;; esac
  test "${#1}" -eq 32
  umask 077
  mkdir -p /state/test-sessions
  pending=$(mktemp /state/test-sessions/.incoming.XXXXXXXX)
  trap "rm -f -- \"$pending\"" EXIT
  head -c 16385 > "$pending"
  test "$(wc -c < "$pending")" -le 16384
  mv -- "$pending" "/state/test-sessions/$1.json"
' sh "${MIRROR_TEST_SITE_ID:?}" < "${MIRROR_TEST_SESSION_FILE:?}"
```

### GitHub Actions

Create a protected GitHub Actions environment for the isolated staging run. Add `MIRROR_TEST_SITE_ID` as an environment variable. Upload the short-lived JSON using `gh secret set MIRROR_TEST_SESSION_JSON --env mirror-isolated-staging < "$MIRROR_TEST_SESSION_FILE"`. Use a manually dispatched, environment-protected job on a trusted branch. Pass `secrets.MIRROR_TEST_SESSION_JSON` through the step’s `env` mapping. Write it with `printf '%s' "$MIRROR_TEST_SESSION_JSON"` to a mode-0600 file in `$RUNNER_TEMP`, install it using the command above, and remove the temporary file and the environment secret after validation. Keep command tracing disabled and upload only reviewed evidence.

### Azure Key Vault

Place the expiring JSON in the staging vault with `az keyvault secret set --vault-name "$MIRROR_TEST_VAULT" --name mirror-disposable-session --file "$MIRROR_TEST_SESSION_FILE" --output none`. From the staging host, with an identity that can read that secret, create a private directory using `umask 077; session_dir=$(mktemp -d)`. Download with `az keyvault secret download --vault-name "$MIRROR_TEST_VAULT" --name mirror-disposable-session --file "$session_dir/session.json" --output none` and set `MIRROR_TEST_SESSION_FILE="$session_dir/session.json"` for the installation command. Remove the local file after installation. Remove the profile from the scanner volume after the test and revoke the session with the provider. The scanner treats expired and mismatched profiles as unavailable.

[Azure release verification and rollback](deployment.md#azure-runshellscript-for-a-reviewed-dynamic-release)

The Production scanner benchmark workflow runs the controlled suite by default. Its owner-permission option runs the bounded Passive Scan benchmark against the exact authorized manifest. [Isolated diagnostic results and live release gates](benchmarks/browser-session-live.md)
