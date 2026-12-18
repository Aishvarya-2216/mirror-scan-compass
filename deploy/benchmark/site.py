"""Serve the frozen framework workload and controlled DoH over verified TLS."""

import json
import ssl
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from time import sleep
from urllib.parse import parse_qs, urlsplit

from suite import SITES, expected_routes

FIXTURE_IP = "192.0.0.10"
BUNDLES = Path("/benchmark/bundles")


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        host = self.headers.get("Host", "")
        parsed = urlsplit(self.path)
        path = parsed.path
        if host == "dns.google" and path == "/resolve":
            query = parse_qs(parsed.query)
            known = query.get("name", [""])[0] in SITES
            answers = [{"type": 1, "data": FIXTURE_IP}] if known and query.get("type") == ["A"] else []
            self.payload("application/dns-json", json.dumps({"Status": 0 if known else 3, "Answer": answers}))
            return
        if host not in SITES:
            self.send_error(404)
            return
        framework, profile = SITES[host]
        if path == "/framework.mjs":
            self.payload("text/javascript", (BUNDLES / f"{framework}.js").read_bytes())
            return
        if path == "/site.css":
            self.payload("text/css", "body{margin:2rem;color:#17213a}button{min-width:44px;min-height:44px}")
            return
        if path == "/payload":
            sleep(0.8)
            self.payload("application/json", json.dumps({"label": "Inventory loaded"}))
            return
        if path == "/slow-parser.js":
            sleep(3.3)
            self.payload("text/javascript", "window.fixtureParserLoaded = true;")
            return
        if path == "/":
            if profile == "redirect":
                self.send_response(302)
                self.send_header("Location", "/home")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
        if path == "/start.mjs":
            q = parse_qs(parsed.query)
            route = q.get("route", [""])[0]
            if route not in expected_routes(profile):
                self.send_error(404)
                return
            root = route in {"/", "/home"}
            markup = self.markup(host, profile, route, root)
            waits = ""
            if root and profile == "hydration":
                waits = "await new Promise(resolve => setTimeout(resolve, 1200));"
            if root and profile == "data":
                waits = "await fetch('/payload').then(response => response.json());"
            defect = ""
            if root and profile == "late-script":
                defect = "setTimeout(() => { throw new Error('Controlled late exception'); }, 2300);"
            self.payload("text/javascript", f"""
                import {{ mount }} from "/framework.mjs";
                {defect}
                {waits}
                const app = document.getElementById("app");
                mount(app, {json.dumps(markup)});
                const ready = () => {{
                    if (!app.querySelector("h1")) {{ requestAnimationFrame(ready); return; }}
                    app.removeAttribute("aria-busy");
                    document.title = {json.dumps('Ready ' + host + ' ' + route)};
                }};
                requestAnimationFrame(ready);
            """)
            return

        route = self.path
        statuses = expected_routes(profile)
        if route not in statuses:
            self.send_error(404)
            return
        slow = '<script src="/slow-parser.js"></script>' if route == "/" and profile == "slow-parser" else ""
        from urllib.parse import urlencode
        script_url = "/start.mjs?" + urlencode({"route": route})
        self.payload("text/html", f"""<!doctype html><html lang="en">
            <meta charset="utf-8"><meta name="viewport" content="width=device-width">
            <title>Loading</title><link rel="stylesheet" href="/site.css">{slow}
            <body><div id="app" aria-busy="true"><main><p>Loading inventory</p></main></div>
            <script type="module" src="{escape(script_url, quote=True)}"></script></body></html>
        """, status=statuses[route])

    @staticmethod
    def markup(host, profile, route, root):
        label = "Missing document" if route == "/missing" else host.split(".")[0].replace("-", " ")
        entry = "/home" if profile == "redirect" else "/"
        link1 = "/details?sort=new" if profile == "nested-query" else "/details"
        link2 = "/missing" if profile == "broken-link" else "/help"
        links = f'<a href="{entry}">Overview</a>'
        if root:
            links += f' <a href="{link1}">Product details</a>'
            if profile != "nested-query":
                links += f' <a href="{link2}">Shipping help</a>'
        elif route.startswith("/details"):
            links += f' <a href="{link2}">Shipping help</a>'
        extra = ""
        if root and profile == "button-name":
            extra = '<button type="button"></button>'
        if root and profile == "image-alt":
            extra = '<img src="data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7">'
        return f'<header><nav aria-label="Catalog">{links}</nav></header><main><h1>{label}</h1><p>Controlled catalog evidence</p>{extra}</main>'

    def payload(self, mime, content, status=200):
        body = content.encode() if isinstance(content, str) else content
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, *_):
        pass


if __name__ == "__main__":
    with ThreadingHTTPServer(("0.0.0.0", 443), Handler) as server:
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain("/benchmark/tls/cert.pem", "/benchmark/tls/key.pem")
        server.socket = tls.wrap_socket(server.socket, server_side=True)
        server.serve_forever()
