"""Frozen controlled benchmark manifest shared by the fixture and the scorer."""

FRAMEWORKS = ("react", "vue", "preact", "lit", "alpine")
PROFILES = (
    "immediate", "hydration", "data", "redirect", "late-script",
    "broken-link", "image-alt", "button-name", "slow-parser", "nested-query",
)
DOMAIN = "bench.mirror-test.example"
SITES = {
    f"{framework}-{profile}.{DOMAIN}": (framework, profile)
    for framework in FRAMEWORKS for profile in PROFILES
}
NATIVE_LABELS = {
    "late-script": ["javascript_exception"],
    "broken-link": ["broken_link"],
    "button-name": ["missing_accessible_name"],
    "slow-parser": ["slow_loading"],
}
AXE_LABELS = {
    "image-alt": ["image-alt"],
    "button-name": ["button-name"],
}


def expected_routes(profile):
    return {
        "/home" if profile == "redirect" else "/": 200,
        "/details?sort=new" if profile == "nested-query" else "/details": 200,
        "/missing" if profile == "broken-link" else "/help": 404 if profile == "broken-link" else 200,
    }
