# MIRROR backend · Phase 1

This local FastAPI service opens **one approved page** in headless Chromium.
It returns the browser's observations, including a screenshot, in one JSON response.
The existing React demo stays separate. There is no database, paid service or API key.

## Install

Use an up-to-date Python 3.11 or newer. From the repository root, run these commands
in a POSIX shell.

```sh
cd backend
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m playwright install --only-shell chromium
```

If Linux reports missing browser libraries, Playwright also provides
`python -m playwright install --with-deps --only-shell chromium`. Installing system
libraries may require an administrator.

## Try the included fixture

Keep both services on **127.0.0.1**. Use separate terminals in `backend/` and
activate the virtual environment in each with `. .venv/bin/activate`.
Do not expose the API through a tunnel, reverse proxy or public interface.

**Terminal 1** serves only the controlled files in `fixture/`.

```sh
python -m http.server 8766 --bind 127.0.0.1 --directory fixture
```

**Terminal 2** approves that exact loopback port for this run and starts the API.

```sh
MIRROR_FIXTURE_PORT=8766 python -m uvicorn app.main:app \
  --host 127.0.0.1 --port 8765 --workers 1 --no-proxy-headers
```

**Terminal 3** checks liveness and requests a scan. Set `permission_confirmed`
to `true` only for a site you own or have explicit permission to test.

```sh
curl -fsS http://127.0.0.1:8765/health
curl -fsS http://127.0.0.1:8765/api/v1/scan \
  -H 'Content-Type: application/json' \
  -d '{"url":"http://127.0.0.1:8766/","permission_confirmed":true}' \
  -o scan.json
```

The health endpoint returns `{"status":"ok"}`. It does not launch Chromium.
Decode the screenshot and print the rest of the scan in the same terminal.

```sh
python - <<'PY'
import base64
import json
from pathlib import Path

result = json.loads(Path("scan.json").read_text())
png = base64.b64decode(result.pop("screenshot_base64"), validate=True)
Path("scan.png").write_bytes(png)
print(json.dumps(result, indent=2))
PY
```

The fixture deliberately throws a JavaScript error and requests a missing image.
Look for both in the report, along with the link that `fixture.js` adds.
Only the commands above save files. The API keeps no scan history. Treat reports
and screenshots as sensitive. Stop both servers with **Ctrl+C** when done.

## How a scan works

1. `app/main.py` checks local access, the JSON body, permission and request limits.
   `app/models.py` defines the Pydantic request and response types.
2. `app/policy.py` matches the exact origin (scheme, hostname and port) against
   server settings **before** looking up any address. For a non-fixture site, all
   IPv4 answers must be public unicast addresses. One validated address is used
   for the entire scan so a DNS change cannot redirect later requests.
3. `app/scanner.py` starts a fresh offline Chromium context. Playwright sends
   browser requests to `app/network.py`. It checks each request, fetches allowed
   resources through HTTPX at the pinned address, and supplies the actual bytes
   to Chromium. HTTPS keeps the original hostname for certificate verification.
4. Playwright listens for errors, waits for the page's `load` event, reads the
   rendered page and captures a 1440 × 900 PNG. Context managers close the
   browser and HTTP client on completion, error or cancellation.

| JSON field | Meaning |
| --- | --- |
| `url`, `title`, `status_code` | Page URL, title (up to 512 characters) and main HTTP status |
| `internal_links` | Up to 100 unique same-origin links found in the rendered document. Links are never followed. |
| `javascript_errors` | Up to 50 uncaught page errors, each capped at 500 characters |
| `failed_requests` | Up to 50 HTTP errors, transport failures or blocked requests with URL, method, optional status and error |
| `load_duration_ms` | Time from navigation through `load`, including the local request checks and excluding browser startup and screenshot capture |
| `screenshot_base64` | Base64-encoded PNG of the visible viewport |

A successfully captured error page can return API status 200 with a page
`status_code` of 404. A failed scan returns a JSON `detail` message. Common API
statuses include 403 for policy or permission, 411/413/415/422 for invalid input,
429 for a busy scanner or rate limit, 502 for a browser or connection failure,
and 504 for a timeout.

## Safety and current limits

- The server **denies all targets by default**. `MIRROR_FIXTURE_PORT` is the
  only loopback exception. Use it exclusively with the trusted local fixture.
  For other approved sites, an operator can set `MIRROR_ALLOWED_ORIGINS` to a
  comma-separated list of bare HTTP(S) origins, such as `https://staging.example.invalid`.
  Wildcards, credentials and IPv6 literals are unsupported. Restart after changing
  settings. Clients cannot change the list.
- Each scan stays on its original origin, even if others are approved.
  Only GET and HEAD are sent. Redirects, additional documents, service workers,
  WebSockets and compressed responses are blocked. Supply the final page URL.
  Third-party assets and some apps that detect offline mode may render differently.
  Late activity after capture can be missed.
- Requests must come from loopback. Browser submissions are disabled. Use one
  worker for the in-memory limit of one active scan and five attempts per rolling
  minute. The JSON body is limited to 4 KiB and the URL to 2,048 characters.
- A scan allows 40 HTTP requests, 2 MiB per resource and 8 MiB total. HTTP
  operations time out after 5 seconds of inactivity. Browser operations have a
  10-second default and the scan has a 15-second deadline plus cleanup.
- Non-fixture scans require Chromium's process sandbox. The trusted fixture uses
  Playwright's default sandbox setting for compatibility with development containers.
  Permission confirmation is an attestation. This local tool has no user
  authentication or ownership verification. Keep it isolated and use only trusted
  sites. Application checks alone cannot replace network and OS isolation.

## Run the tests

From `backend/` with the virtual environment active, run `python -m pytest -q`.
The tests start temporary loopback servers on free ports. They use real Chromium
to check page data, screenshots, failure handling, timeouts and cleanup. A second
server records unexpected traffic. DNS and public-address checks use test doubles
so no public site is scanned. The manual servers above are unnecessary.
