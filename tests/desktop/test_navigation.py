import pytest

from apps.desktop.navigation import NavigationGuard

guard = NavigationGuard("http://127.0.0.1:47800")


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:47800/",
        "http://127.0.0.1:47800/c/abc?x=1#y",
        "HTTP://127.0.0.1:47800/login",
    ],
)
def test_gateway_origin_loads_inside(url: str) -> None:
    assert guard.decide(url) == "allow"


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/docs",
        "http://127.0.0.1:47801/",
        "http://localhost:47800/",
        "https://127.0.0.1:47800/",
    ],
)
def test_other_web_origins_go_to_the_system_browser(url: str) -> None:
    assert guard.decide(url) == "external"


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "javascript:alert(1)",
        "data:text/html,<b>x</b>",
        "blob:http://127.0.0.1:47800/x",
        "ftp://example.com/a",
        "",
        "about:blank",
        "http://user:pw@127.0.0.1:47800/",
        "http:///x",
    ],
)
def test_other_schemes_and_odd_urls_are_refused(url: str) -> None:
    assert guard.decide(url) == "deny"
