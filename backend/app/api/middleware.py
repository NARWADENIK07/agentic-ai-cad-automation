"""Correlation-id middleware (C4, C11), written as plain ASGI so streaming bodies are untouched.

Reads ``X-Correlation-ID`` (kept only if it looks like an id), else generates one; stores it
on ``request.state``, binds it to the log context and echoes it in the response header.
"""

from __future__ import annotations

import re

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from common.ids import new_correlation_id
from common.logging import log_context

HEADER = "x-correlation-id"
VALID = re.compile(r"[A-Za-z0-9._-]{8,64}")


class CorrelationIdMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        incoming = dict(scope["headers"]).get(HEADER.encode(), b"").decode("latin-1")
        correlation_id = incoming if VALID.fullmatch(incoming) else new_correlation_id()
        scope.setdefault("state", {})["correlation_id"] = correlation_id

        async def send_with_header(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = [
                    (k, v)
                    for k, v in message.get("headers", [])
                    if k.lower() != HEADER.encode()
                ]
                headers.append((HEADER.encode(), correlation_id.encode()))
                message = {**message, "headers": headers}
            await send(message)

        with log_context(correlation_id=correlation_id):
            await self.app(scope, receive, send_with_header)
