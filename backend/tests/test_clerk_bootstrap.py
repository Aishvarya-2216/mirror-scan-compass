from datetime import datetime, timedelta, timezone
from ipaddress import IPv4Address

import httpx
import pytest
from pydantic import ValidationError

from app.clerk_bootstrap import BootstrapReview
from app.network import Budget, DependencyClient, Network, ResourceRefusal
from app.policy import Target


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


def test_review_configuration_can_describe_but_never_activate_the_operation():
    review = {
        "enabled": False, "registered_site_origin": "https://qa.example",
        "isolated_frontend_api_origin": "https://disposable.clerk.accounts.dev",
        "method": "POST", "path": "/v1/dev_browser", "request_body": "empty",
        "max_invocations_per_scan": 1, "redirects": False, "retries": False,
        "authorization_expires_at": datetime.now(timezone.utc) + timedelta(minutes=20),
        "subsequent_credential_requests": [],
    }
    assert BootstrapReview.model_validate(review).enabled is False
    for change in (
        {"enabled": True}, {"path": "/v1/dev_browser?credential=x"}, {"redirects": True}, {"retries": True},
        {"isolated_frontend_api_origin": "https://*.clerk.accounts.dev"},
        {"registered_site_origin": "http://169.254.169.254"}, {"request_body": "arbitrary"},
        {"subsequent_credential_requests": ["/v1/client"]},
        {"authorization_expires_at": datetime.now(timezone.utc) - timedelta(minutes=1)},
    ):
        with pytest.raises(ValidationError):
            BootstrapReview.model_validate(review | change)
