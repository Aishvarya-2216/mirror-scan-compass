# MIRROR Threat Model

- **SSRF & Metadata Exposure**: `url_safety.py` and `egress_proxy.py` reject non-HTTP(S) schemes, embedded credentials, localhost, RFC1918, link-local, `169.254.169.254`, `168.63.129.16`, IPv6 ULA/loopback, and non-standard ports.
- **DNS Rebinding**: `EgressPolicy` resolves DNS once, verifies every returned IP via `is_public_ip()`, and pins the resolved IP for the connection.
- **Browser Isolation**: Sandboxed Chromium for production and public targets, fresh contexts per job, `pids_limit: 192`, `mem_limit: 1536m`, `cpus: 1.5`.
- **Credential & Token Leakage**: `redaction.py` strips embedded credentials, sensitive query parameters, and Bearer/Basic tokens from evidence.
- **Residual Risks**: Public passive inspection still relies on operator-enforced egress policy; `Standard_B2als_v2` (4 GB RAM) limits concurrency to 1 active browser scan.

## Rendering, exploration and retained evidence

Dynamic inspection requires active registration and explicit permission confirmation. Multi-page passive traversal works without domain
control and remains within one exact origin. Each continuation repeats
authorization and public-address validation before connecting. Continuation
tokens are opaque, short-lived, tied to the registration, bounded in number,
and invalidated by revocation. A restart discards continuation state. The
scanner reports access-controlled HTTP responses and visible human verification
as blocked and stops discovering links from those pages. It also honors page
and link `nofollow` directives during passive route discovery. Each visit uses an isolated, offline browser context with service
workers disabled. Network transport handles only allowlisted methods and
resource kinds, exact pinned destinations, and bounded redirects. Suggested
dependency origins are observations. An operator must explicitly approve them
before a later run can contact them.

Reviewed staging plans are read from the operator's private approval mount.
They apply to one exact HTTPS origin and path with an expiry and a bounded set
of named controls. The scanner closes transport before the first action,
disallows navigation and submit controls, and can check browser validity using
synthetic values without submitting them. A restart cancels in-memory work.
Permission revocation cancels in-flight inspection. Fresh-context verification
runs within the same wall-clock, request, and byte limits.

The history schema is additive to the private registry database. It contains
origins and counts, is owner-scoped, and prunes records on startup and access
after 30 days. History is capped at 100 entries per owner. Full exports may
include site-controlled text and require the same care as the live evidence.
