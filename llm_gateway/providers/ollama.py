"""Ollama provider over HTTP (F08).

Talks to ``POST {base_url}/api/chat`` with ``stream=false``. The model counts as
local only when the base URL host is loopback, whatever the config says.
Transient failures (connection, timeout, HTTP 429/5xx) raise a retryable
``LLM_UNAVAILABLE``; other failures raise a non-retryable one.
"""

from __future__ import annotations

import base64

from typing import Any
from urllib.parse import urlparse

import httpx

from common.errors import CADError, ErrorCode
from llm_gateway.models import ChatResult, Message, ModelInfo, Usage

_LOOPBACK = {"localhost", "127.0.0.1", "::1"}


def is_loopback_url(url: str) -> bool:
    """True when the URL host is this machine."""
    return (urlparse(url).hostname or "") in _LOOPBACK


def _wire(message: Message) -> dict[str, Any]:
    """The Ollama JSON for one message; ``images`` (base64) appears only when the message has any."""
    out: dict[str, Any] = {"role": message.role, "content": message.content}
    if message.images:
        out["images"] = [
            base64.b64encode(i.data).decode("ascii") for i in message.images
        ]
    return out


class OllamaProvider:
    """Chat against an Ollama server."""

    def __init__(
        self,
        *,
        base_url: str = "http://localhost:11434",
        model: str,
        context_size: int = 8192,
        provider_id: str = "ollama",
        transport: httpx.BaseTransport | None = None,
        seed: int | None = None,
        max_output_tokens: int | None = None,
        think: bool | None = None,
    ) -> None:
        """``seed``, ``max_output_tokens`` (thinking included) and ``think`` are sent only when they are set (F39)."""
        self._base_url = base_url.rstrip("/")
        self._transport = transport
        self._think = think
        extra = {"seed": seed, "num_predict": max_output_tokens}
        self._options = {k: v for k, v in extra.items() if v is not None}
        self._info = ModelInfo(
            provider_id=provider_id,
            model_id=model,
            context_size=context_size,
            is_local=is_loopback_url(self._base_url),
        )

    @property
    def info(self) -> ModelInfo:
        return self._info

    def chat(
        self,
        messages: list[Message],
        *,
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.0,
        timeout_seconds: float = 60.0,
    ) -> ChatResult:
        body: dict[str, Any] = {
            "model": self._info.model_id,
            "messages": [_wire(m) for m in messages],
            "stream": False,
            "options": {
                "temperature": temperature,
                "num_ctx": self._info.context_size,
                **self._options,
            },
        }
        if self._think is not None:
            body["think"] = self._think
        if json_schema is not None:
            body["format"] = json_schema
        try:
            with httpx.Client(
                transport=self._transport, timeout=timeout_seconds
            ) as client:
                response = client.post(f"{self._base_url}/api/chat", json=body)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise CADError(
                ErrorCode.LLM_UNAVAILABLE,
                "The local model server did not answer.",
                retryable=True,
                details={
                    "provider": self._info.provider_id,
                    "reason": type(exc).__name__,
                },
            ) from exc
        if response.status_code == 429 or response.status_code >= 500:
            raise CADError(
                ErrorCode.LLM_UNAVAILABLE,
                "The model server is temporarily unavailable.",
                retryable=True,
                details={
                    "provider": self._info.provider_id,
                    "status": response.status_code,
                },
            )
        if response.status_code != 200:
            raise CADError(
                ErrorCode.LLM_UNAVAILABLE,
                "The model server rejected the request (check the model name and settings).",
                retryable=False,
                details={
                    "provider": self._info.provider_id,
                    "status": response.status_code,
                },
            )
        try:
            payload = response.json()
            text = payload["message"]["content"]
            if not isinstance(text, str):
                raise TypeError("content is not text")
        except (ValueError, KeyError, TypeError) as exc:
            raise CADError(
                ErrorCode.LLM_UNAVAILABLE,
                "The model server returned an unreadable answer.",
                retryable=False,
                details={"provider": self._info.provider_id},
            ) from exc
        usage = Usage(
            prompt_tokens=int(payload.get("prompt_eval_count") or 0),
            completion_tokens=int(payload.get("eval_count") or 0),
            calls=1,
        )
        return ChatResult(text=text, usage=usage, model_id=self._info.model_id)
