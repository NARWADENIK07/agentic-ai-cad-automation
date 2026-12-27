"""Helpers for the cloud provider tests (F36). Every request goes to ``httpx.MockTransport``; nothing leaves the machine."""

from __future__ import annotations

import json
from typing import Any

import httpx

from llm_gateway import LLMGateway, Message, PrivacyPolicy, RetryPolicy

KEY = "sk-live-abcdef123456"
USER = [
    Message(role="system", content="You extract. Reply with JSON."),
    Message(role="user", content="make a plate SECRET-REQUEST"),
]


class Server:
    """A scripted HTTP server. ``replies``: ``(status, json or text, headers)`` or an exception."""

    def __init__(self, *replies: Any) -> None:
        self.replies = list(replies)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        status, body, *rest = reply
        headers = rest[0] if rest else {}
        if isinstance(body, str):
            return httpx.Response(status, text=body, headers=headers)
        return httpx.Response(status, json=body, headers=headers)

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self)

    def body(self, index: int = 0) -> dict[str, Any]:
        return json.loads(self.requests[index].content)


def gateway(provider: Any, *, allow: bool = True) -> tuple[LLMGateway, list[float]]:
    sleeps: list[float] = []
    return (
        LLMGateway(
            provider,
            policy=PrivacyPolicy(allow_external_data_transfer=allow),
            retry=RetryPolicy(
                max_attempts=3, backoff_seconds=1.0, max_backoff_seconds=8.0
            ),
            sleep=sleeps.append,
        ),
        sleeps,
    )
