from datetime import datetime, timedelta, timezone
from ipaddress import IPv4Address

import httpx
import pytest
from pydantic import ValidationError

from app.clerk_bootstrap import BootstrapReview
from app.network import Budget, DependencyClient, Network, ResourceRefusal
from app.policy import Target
from app.scanner import browser_session


@pytest.fixture
def bootstrap_review():
    return {
        "enabled": False, "registered_site_origin": "https://qa.example",
        "isolated_frontend_api_origin": "https://disposable.clerk.accounts.dev",
        "method": "POST", "path": "/v1/dev_browser", "request_body": "empty",
        "max_invocations_per_scan": 1, "redirects": False, "retries": False,
        "authorization_expires_at": datetime.now(timezone.utc) + timedelta(minutes=20),
        "subsequent_credential_requests": [],
    }


@pytest.mark.anyio
async def test_development_bootstrap_identifies_the_blocker_without_network_dispatch():
    app = Target(httpx.URL("https://qa.example/"), IPv4Address("192.0.0.10"))
    dev = Target(httpx.URL("https://disposable.clerk.accounts.dev/"), IPv4Address("192.0.0.11"))

    async def unexpected(request):
        pytest.fail(f"Unexpected {request.method} reached the transport")

    async with httpx.AsyncClient(transport=httpx.MockTransport(unexpected)) as client:
        approved = {"https://disposable.clerk.accounts.dev": DependencyClient(dev, client, True)}
        budget = Budget(request_limit=40)
        network = Network(app, client, budget, dependencies=approved)
        with pytest.raises(ResourceRefusal, match="Clerk development-browser identity") as error:
            await network.fetch("POST", str(dev.url.join("/v1/dev_browser?simulated=value")), resource_type="fetch")
        assert error.value.kind == "non_passive_method" and "simulated" not in str(error.value)
        with pytest.raises(ResourceRefusal, match=r"^Only GET and HEAD are allowed\.$"):
            await network.fetch("POST", "https://other.clerk.accounts.dev/v1/dev_browser", resource_type="fetch")
        with pytest.raises(ResourceRefusal, match=r"^Only GET and HEAD are allowed\.$"):
            await network.fetch("POST", str(dev.url.join("/v1/sessions")), resource_type="fetch")
        assert budget.requests == 0


def test_review_configuration_can_describe_but_never_activate_the_operation(bootstrap_review):
    assert BootstrapReview.model_validate(bootstrap_review).enabled is False
    for change in (
        {"enabled": True}, {"path": "/v1/dev_browser?credential=x"}, {"redirects": True}, {"retries": True},
        {"isolated_frontend_api_origin": "https://*.clerk.accounts.dev"},
        {"registered_site_origin": "http://169.254.169.254"}, {"request_body": "arbitrary"},
        {"subsequent_credential_requests": ["/v1/client"]},
        {"authorization_expires_at": datetime.now(timezone.utc) - timedelta(minutes=1)},
    ):
        with pytest.raises(ValidationError):
            BootstrapReview.model_validate(bootstrap_review | change)


def test_fixture_request_admission_is_exact(bootstrap_review):
    review = BootstrapReview.model_validate(bootstrap_review)
    request = {
        "initiating_origin": review.registered_site_origin,
        "method": "POST",
        "url": review.isolated_frontend_api_origin + "/v1/dev_browser",
        "body": None,
    }
    assert review.matches_fixture_request(**request)
    for change in (
        {"initiating_origin": "https://unapproved.example"},
        {"method": "PUT"},
        {"body": b"unexpected"},
        {"url": request["url"] + "?unexpected=value"},
        {"url": "https://another.clerk.accounts.dev/v1/dev_browser"},
    ):
        assert not review.matches_fixture_request(**(request | change))


@pytest.mark.anyio
async def test_isolated_browser_hydrates_after_a_one_use_dev_browser_bootstrap(bootstrap_review):
    review = BootstrapReview.model_validate(bootstrap_review)
    app = review.registered_site_origin
    provider = review.isolated_frontend_api_origin
    target = Target(httpx.URL(app), IPv4Address("127.0.0.1"))
    identity = "synthetic-fixture-identity"
    client_url = provider + "/v1/client?__clerk_db_jwt=" + identity
    bootstrap_calls = 0
    authorized_reads = 0
    denied_requests = []
    fixture_page = f"""<!doctype html><html lang="en"><title>Loading</title>
        <main aria-busy="true">Initializing browser session</main>
        <script>
          (async () => {{
            const provider = "{provider}";
            const bootstrap = await fetch(provider + "/v1/dev_browser", {{method: "POST"}});
            if (!bootstrap.ok) return;
            const session = await bootstrap.json();
            const client = await fetch(provider + "/v1/client?__clerk_db_jwt=" + encodeURIComponent(session.id));
            if (!client.ok || (await client.json()).signed_in !== false) return;
            const replay = await fetch(provider + "/v1/dev_browser", {{method: "POST"}});
            if (replay.status !== 403) return;
            const application = document.querySelector("main");
            application.removeAttribute("aria-busy");
            application.textContent = "Signed-out application ready";
            document.title = application.textContent;
          }})();
        </script></html>"""

    async def fixture_transport(route):
        nonlocal bootstrap_calls, authorized_reads
        request = route.request
        if request.url == app + "/" and request.method == "GET":
            await route.fulfill(status=200, content_type="text/html", body=fixture_page)
            return
        # Match the real browser's origin, exact bodyless POST and one-attempt budget.
        headers = await request.all_headers()
        initiating_origin = headers.get("origin", "")
        cors = {"access-control-allow-origin": app, "cache-control": "no-store"}
        if bootstrap_calls == 0 and review.matches_fixture_request(
            initiating_origin=initiating_origin, method=request.method,
            url=request.url, body=request.post_data_buffer,
        ):
            bootstrap_calls += 1
            await route.fulfill(status=200, headers=cors, json={"id": identity})
        elif (bootstrap_calls == 1 and authorized_reads == 0 and initiating_origin == app
              and request.method == "GET" and request.url == client_url):
            authorized_reads += 1
            await route.fulfill(status=200, headers=cors, json={"signed_in": False})
        else:
            denied_requests.append((request.method, request.url))
            await route.fulfill(status=403, headers=cors)

    async with browser_session(target) as browser:
        async with await browser.new_context(offline=True, service_workers="block") as context:
            await context.route("**/*", fixture_transport)
            page = await context.new_page()
            await page.goto(app)
            await page.get_by_text("Signed-out application ready").wait_for(timeout=6_000)
            assert await page.title() == "Signed-out application ready"
    assert bootstrap_calls == authorized_reads == 1
    assert denied_requests == [("POST", provider + "/v1/dev_browser")]
