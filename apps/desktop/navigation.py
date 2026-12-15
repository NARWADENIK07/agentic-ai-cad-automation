"""Navigation rules of the web view (F20). Pure: no Qt."""

from __future__ import annotations

from typing import Literal
from urllib.parse import urlsplit

Decision = Literal["allow", "external", "deny"]


class NavigationGuard:
    """Only the gateway origin loads inside the view; other web links go to the system browser."""

    def __init__(self, origin: str) -> None:
        self.origin = origin.rstrip("/").lower()

    def decide(self, url: str) -> Decision:
        parts = urlsplit(url.strip())
        scheme = parts.scheme.lower()
        if scheme not in (
            "http",
            "https",
        ):  # file:, javascript:, data:, blob:, ftp: ... never
            return "deny"
        if not parts.hostname or parts.username or parts.password:
            return "deny"
        origin = f"{scheme}://{parts.netloc}".lower()
        return "allow" if origin == self.origin else "external"
