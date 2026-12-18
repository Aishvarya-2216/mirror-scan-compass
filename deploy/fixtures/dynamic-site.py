"""Serve test DoH and page content on an isolated Compose network."""

import json
import ssl
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

FIXTURE_HOST = "catalog.mirror-test.example"
FIXTURE_ADDRESS = "192.0.0.10"


class Handler(BaseHTTPRequestHandler):
    bootstrap_posts = 0

    def do_POST(self):
        if self.headers.get("Host") == FIXTURE_HOST and self.path == "/v1/dev_browser":
            type(self).bootstrap_posts += 1
            self.send_payload("application/json", '{"id":"disposable-fixture-device"}')
        else:
            self.send_error(405)

    def do_GET(self):
        parsed = urlsplit(self.path)
        if parsed.path == "/resolve":
            params = parse_qs(parsed.query)
            answers = []
            if self.headers.get("Host") != "dns.google":
                self.send_error(404)
                return
            if params.get("name") == ["_mirror-verification." + FIXTURE_HOST] and params.get("type") == ["TXT"]:
                answers.append({"type": 16, "data": '"mirror-verify=controlled-fixture"'})
            elif params.get("name") == [FIXTURE_HOST] and params.get("type") == ["A"]:
                answers.append({"type": 1, "data": FIXTURE_ADDRESS})
            self.send_payload("application/dns-json", json.dumps({"Status": 0, "Answer": answers}))
            return
        if self.headers.get("Host") != FIXTURE_HOST:
            self.send_error(404)
            return

        if parsed.path == "/.well-known/mirror-verification.txt":
            challenge = Path("/dynamic-test/tls/verify.txt")
            expected = challenge.read_text().strip() if challenge.exists() else ""
            self.send_payload("text/plain", (expected or "mirror-verify=controlled-fixture") + "\n")
            return
        if parsed.path == "/session/data":
            if "fixture_visitor=anonymous" not in self.headers.get("Cookie", ""):
                self.send_error(401)
                return
            self.send_payload("text/plain", "Anonymous session ready")
            return
        if parsed.path == "/session/status":
            self.send_payload("application/json", json.dumps({"bootstrap_posts": self.bootstrap_posts}))
            return
        if parsed.path == "/session/private":
            if "fixture_account=disposable" not in self.headers.get("Cookie", ""):
                self.send_error(401)
                return
            self.send_payload("text/html", "<title>Disposable account</title><main><h1>Test inventory</h1></main>")
            return
        if parsed.path == "/late.js":
            self.send_payload("text/javascript", """
                document.title = 'Late asset loaded';
                fetch('/slow.js').catch(() => {});
            """)
            return
        if parsed.path == "/slow.js":
            time.sleep(5.5)
            self.send_payload("text/javascript", "document.title = 'Late script executed';")
            return
        pages = {
            "/": """<title>Loading</title><progress></progress>
              <main><h1>Catalog</h1><a href="/details">Details</a><a href="/more">More</a></main>
              <script>setTimeout(() => {
                document.querySelector('progress').remove();
                document.title = 'Catalog hydrated';
              }, 1700);</script>""",
            "/details": "<title>Details</title><h1>Details</h1>",
            "/more": "<title>More</title><h1>More</h1>",
            "/session": """<title>Initializing</title><main aria-busy="true">Loading</main>
                <script>fetch('/session/data').then(response => {
                    if (!response.ok) return;
                    const main = document.querySelector('main');
                    main.removeAttribute('aria-busy');
                    main.innerHTML = '<h1>Anonymous session ready</h1><a href="/session/linked">Inventory</a>';
                    document.title = 'Anonymous session ready';
                });</script>""",
            "/session/linked": "<title>Shared browser state</title><main><h1>Inventory</h1></main>",
            "/session/blocked": """<title>Blocked development bootstrap</title>
                <main><h1>Development bootstrap diagnostic</h1></main>
                <script>
                  fetch('/v1/dev_browser', {method: 'POST'}).catch(() => {}).then(async () => {
                    const state = await (await fetch('/session/status')).json();
                    document.title = 'Bootstrap requests: ' + state.bootstrap_posts;
                  });
                </script>""",
            "/slow": """<title>Slow resource</title><h1>Slow resource</h1><progress></progress>
                <script>setTimeout(() => {
                    const script = document.createElement('script');
                    script.src = '/late.js';
                    document.head.appendChild(script);
                }, 25_300);</script>""",
            "/stalled": """<title>Stalled</title><h1>Stalled</h1><progress></progress>
              <script>setTimeout(() => {
                const until = performance.now() + 16000;
                while (performance.now() < until) {}
              }, 2200);</script>""",
        }
        if parsed.path not in pages:
            self.send_error(404)
            return
        if parsed.path == "/session/linked" and "fixture_visitor=anonymous" not in self.headers.get("Cookie", ""):
            self.send_error(401)
            return
        cookie = "fixture_visitor=anonymous; Secure; HttpOnly; Path=/" if parsed.path == "/session" else None
        self.send_payload("text/html", "<!doctype html>" + pages[parsed.path], cookie=cookie)

    def send_payload(self, mime, payload, cookie=None):
        data = payload.encode()
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, *_):
        pass


with ThreadingHTTPServer(("0.0.0.0", 443), Handler) as server:
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain("/dynamic-test/tls/cert.pem", "/dynamic-test/tls/key.pem")
    server.socket = tls.wrap_socket(server.socket, server_side=True)
    server.serve_forever()
