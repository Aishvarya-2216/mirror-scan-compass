"""Serve test DoH and page content on an isolated Compose network."""

import json
import ssl
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

FIXTURE_HOST = "catalog.mirror-test.example"
FIXTURE_ADDRESS = "192.0.0.10"


class Handler(BaseHTTPRequestHandler):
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
            self.send_payload("text/plain", "mirror-verify=controlled-fixture\n")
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
        self.send_payload("text/html", "<!doctype html>" + pages[parsed.path])

    def send_payload(self, mime, payload):
        data = payload.encode()
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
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
