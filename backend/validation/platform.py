"""Repeatable local rendering benchmark across retail, CMS and app patterns."""

import argparse
import asyncio
import json
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import IPv4Address
from threading import Thread
from time import monotonic

import httpx

from app.network import Budget
from app.policy import Target
from app.readiness import ENTRY_WINDOW_MS, Rendering, observe_rendering
from app.scanner import VIEWPORTS, Device, browser_session, observe, open_page

PATTERNS = {
    "article": "<article><h1>News</h1><p>Latest stories</p></article>",
    "catalog": "<main><h1>Catalog</h1><ul><li>Tea</li><li>Coffee</li></ul></main>",
    "product": "<main><h1>Product details</h1><label>Quantity <select><option>1</option></select></label></main>",
    "help": '<main><h1>Help</h1><details><summary>Shipping</summary>Three days</details></main>',
    "table": "<main><h1>Scores</h1><table><caption>Results</caption><tr><td>21</td></tr></table></main>",
    "form": '<main><h1>Newsletter</h1><form><label>Email <input type="email" required></label></form></main>',
    "navigation": '<main><h1>Portal</h1><nav><a href="/help/static">Help</a></nav></main>',
    "media": '<main><h1>Gallery</h1><svg width="200" height="50" role="img" aria-label="Landscape"><rect width="200" height="50"/></svg></main>',
    "events": '<main><h1>Events</h1><article><time datetime="2030-06-02">June 2</time></article></main>',
    "documentation": '<main><h1>Reference</h1><pre><code>npm run test</code></pre><a href="#build">Build</a><section id="build">Build locally</section></main>',
    "portfolio": '<main><h1>Work samples</h1><figure><div class="tile"></div><figcaption>Poster design</figcaption></figure></main>',
    "pricing": '<main><h1>Pricing</h1><section><h2>Standard</h2><p>Free</p></section><section><h2>Plus</h2><p>10 annually</p></section></main>',
    "search": '<main><h1>Search</h1><form role="search"><label>Find products <input type="search"></label></form></main>',
    "weather": '<main><h1>Forecast</h1><dl><dt>Today</dt><dd>Cloudy</dd><dt>Tomorrow</dt><dd>Rain</dd></dl></main>',
    "checkout-preview": '<main><h1>Basket</h1><output>2 items</output><p>Total: 24</p><button type="button">Review</button></main>',
    "puzzle": '<main><h1>Puzzle</h1><canvas width="100" height="60"></canvas><p>Choose a tile</p></main>',
    "videos": '<main><h1>Video lessons</h1><video controls width="180" aria-label="Introduction"></video></main>',
    "feed": '<main><h1>Updates</h1><ol><li><article><h2>First release</h2><p>General availability</p></article></li></ol></main>',
    "directory": '<main><h1>Directory</h1><address>Community Center<br>42 High Street</address></main>',
    "comparison": '<main><h1>Compare plans</h1><table><caption>Features</caption><thead><tr><th>Basic</th><th>Pro</th></tr></thead><tbody><tr><td>Yes</td><td>Yes</td></tr></tbody></table></main>',
    "recipe": '<main><h1>Flatbread</h1><h2>Ingredients</h2><ul><li>Flour</li><li>Water</li></ul><h2>Steps</h2><ol><li>Mix</li><li>Bake</li></ol></main>',
    "dashboard-public": '<main><h1>Service status</h1><meter min="0" max="100" value="99">99%</meter><p>Service available</p></main>',
    "map-legend": '<main><h1>Visitor map</h1><svg viewBox="0 0 200 60" width="200"><circle cx="35" cy="32" r="12"/></svg><p>North entrance</p></main>',
    "web-component": '<main><h1>Components</h1><product-card><template shadowrootmode="open"><strong>Product card</strong></template></product-card></main>',
    "settings-demo": '<main><h1>Preferences</h1><fieldset><legend>Notifications</legend><label><input type="checkbox"> Browser</label></fieldset></main>',
    "reading-list": '<main><h1>Reading list</h1><section aria-label="Today"><a href="/article/static">News briefing</a></section></main>',
}
STRATEGIES = ("static", "module", "data", "hydration")
HEADER = '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        parts = self.path.split("/")
        if self.path == "/site.css":
            self.send_payload("text/css", "body { margin: 1em; color: #293043 } main { max-width: 60rem }")
            return
        if self.path == "/mount.js":
            self.send_payload("text/javascript", """
                const root = document.querySelector('[aria-busy]');
                root.innerHTML = document.querySelector('template').innerHTML;
                root.removeAttribute('aria-busy');
                root.dataset.fixtureReady = '';
            """)
            return
        if len(parts) == 3 and parts[1] == "data" and parts[2] in PATTERNS:
            self.send_payload("application/json", json.dumps({"body": PATTERNS[parts[2]]}))
            return
        if len(parts) != 3 or parts[1] not in PATTERNS or parts[2] not in STRATEGIES:
            self.send_error(404)
            return
        _, name, strategy = parts
        content = PATTERNS[name]
        if strategy == "static":
            body = f'<div data-fixture-ready>{content}</div>'
        elif strategy == "module":
            body = (
                f'<div aria-busy="true">Loading</div><template>{content}</template>'
                '<script type="module" src="/mount.js"></script>'
            )
        elif strategy == "data":
            body = f"""<div aria-busy="true">Loading</div><script>
                fetch('/data/{name}').then(r => r.json()).then(data => {{
                    const root = document.querySelector('[aria-busy]');
                    root.innerHTML = data.body;
                    root.removeAttribute('aria-busy');
                    root.dataset.fixtureReady = '';
                }});
            </script>"""
        else:
            body = f"""<div aria-busy="true">{content}<span>Loading controls</span></div><script>
                setTimeout(() => {{
                    const root = document.querySelector('[aria-busy]');
                    root.querySelector('span').remove();
                    root.removeAttribute('aria-busy');
                    root.dataset.fixtureReady = '';
                }}, 450);
            </script>"""
        self.send_payload(
            "text/html",
            f'{HEADER}<title>{name}</title><link rel="stylesheet" href="/site.css"><body>{body}</body></html>',
        )

    def send_payload(self, content_type: str, content: str) -> None:
        payload = content.encode()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format: str, *args: object) -> None:
        pass


@contextmanager
def serve() -> Iterator[str]:
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


async def measure(repetitions: int, workers: int) -> dict[str, object]:
    slots = asyncio.Semaphore(workers)
    attempts: Counter[str] = Counter()
    successes: Counter[str] = Counter()
    failures: Counter[str] = Counter()
    reasons: Counter[str] = Counter()
    started = monotonic()
    with serve() as base:
        address = IPv4Address("127.0.0.1")
        async with browser_session(Target(httpx.URL(base), address)) as browser:
            async def trial(pattern: str, strategy: str, device: Device) -> None:
                key = f"{pattern}/{strategy}/{device}"
                async with slots:
                    attempts[key] += 1
                    site = httpx.URL(f"{base}/{pattern}/{strategy}").copy_with(host=f"{pattern}-{strategy}.example")
                    target = Target(site, address)
                    async with open_page(browser, target, Budget(), device=device) as (page, network):
                        rendering: list[Rendering] = []

                        async def after_commit() -> None:
                            rendering.append(await observe_rendering(page, network, ENTRY_WINDOW_MS))

                        observation = await observe(page, network, crawl=True, after_commit=after_commit)
                        visible_content = await page.locator("[data-fixture-ready] h1").is_visible()
                        screenshot = await page.screenshot(type="png", timeout=4000)
                        if (
                            observation.status_code == 200 and rendering[0].status == "settled"
                            and visible_content and screenshot.startswith(b"\x89PNG")
                        ):
                            successes[key] += 1
                        else:
                            failures[key] += 1
                            reasons.update(rendering[0].reasons)
                            if not visible_content:
                                reasons["Expected content absent"] += 1
                            if observation.status_code != 200:
                                reasons[f"HTTP {observation.status_code}"] += 1

            await asyncio.gather(*(
                trial(pattern, strategy, device)
                for _ in range(repetitions)
                for pattern in PATTERNS
                for strategy in STRATEGIES
                for device in VIEWPORTS
            ))
    total = sum(attempts.values())
    succeeded = sum(successes.values())
    return {
        "distinct_fixture_sites": len(PATTERNS) * len(STRATEGIES),
        "viewports": list(VIEWPORTS),
        "distinct_page_viewport_pairs": len(attempts),
        "repetitions": repetitions,
        "executions": total,
        "rendered": succeeded,
        "rendering_rate": succeeded / total,
        "seconds": round(monotonic() - started, 2),
        "failures": dict(sorted(failures.items())),
        "failure_reasons": dict(reasons.most_common()),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repetitions", type=int, choices=range(1, 31), default=4)
    parser.add_argument("--workers", type=int, choices=range(1, 7), default=4)
    args = parser.parse_args()
    metrics = asyncio.run(measure(args.repetitions, args.workers))
    print(json.dumps(metrics, indent=2))
    if float(str(metrics["rendering_rate"])) < 0.95:
        raise SystemExit("Rendering benchmark fell below 95%")
