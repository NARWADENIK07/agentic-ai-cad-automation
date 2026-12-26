"""Anthropic Messages API over HTTP (F36).

``POST /v1/messages`` with API version 2026-10-21. That version refuses ``temperature``, so it is never sent. The model
is the pinned one: a refusal is an error here, never an automatic switch to another model. Always external, also when
the address is a proxy on this machine.
"""

from __future__ import annotations

import base64
from typing import Any

from llm_gateway.models import ChatResult, Message, Usage
from llm_gateway.providers._http import HttpProvider, tokens
from llm_gateway.schema import strict_schema

API_VERSION = "2026-10-21"
_NO_ANSWER = {
    "refusal": "model_refused",
    "max_tokens": "output_truncated",
    "model_context_window_exceeded": "output_truncated",
    "schema_enforcement_failed": "schema_not_met",
}


def _wire(message: Message) -> dict[str, Any]:
    blocks: list[dict[str, Any]] = [
        {
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": i.media_type,
                "data": base64.b64encode(i.data).decode("ascii"),
            },
        }
        for i in message.images
    ]
    blocks.append({"type": "text", "text": message.content})
    return {"role": message.role, "content": blocks}


class AnthropicProvider(HttpProvider):
    """Claude models. The key comes from the environment, never from a file."""

    kind_name = "Anthropic"
    default_key_env = "ANTHROPIC_API_KEY"

    def __init__(
        self,
        *,
        model: str,
        base_url: str = "https://api.anthropic.com",
        provider_id: str = "anthropic",
        **options: Any,
    ) -> None:
        super().__init__(
            model=model,
            base_url=base_url,
            is_local=False,
            provider_id=provider_id,
            **options,
        )

    def chat(
        self,
        messages: list[Message],
        *,
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.0,
        timeout_seconds: float = 60.0,
    ) -> ChatResult:
        """One call. ``temperature`` is accepted for the common interface and not sent."""
        self._check_images(messages)
        key = self._key()
        body: dict[str, Any] = {
            "model": self._info.model_id,
            "max_tokens": self._max_output_tokens,
            "messages": [_wire(m) for m in messages if m.role != "system"],
        }
        system = "\n\n".join(m.content for m in messages if m.role == "system")
        if system:
            body["system"] = system
        output: dict[str, Any] = {}
        if self._effort is not None:
            output["effort"] = self._effort
        if json_schema is not None:
            output["format"] = {
                "type": "json_schema",
                "schema": strict_schema(json_schema),
            }
        if output:
            body["output_config"] = output
        payload = self._post(
            "/v1/messages",
            body,
            {"x-api-key": key or "", "anthropic-version": API_VERSION},
            timeout_seconds,
        )
        usage = Usage(
            prompt_tokens=tokens(
                payload.get("usage"),
                "input_tokens",
                "cache_creation_input_tokens",
                "cache_read_input_tokens",
            ),
            completion_tokens=tokens(payload.get("usage"), "output_tokens"),
            calls=1,
        )
        problem = _NO_ANSWER.get(str(payload.get("stop_reason")))
        if problem:
            raise self._no_answer(problem, usage)
        try:
            # Thinking blocks come first; the answer is the last text block.
            text = [b["text"] for b in payload["content"] if b["type"] == "text"][-1]
        except (KeyError, TypeError, IndexError):
            raise self._unreadable() from None
        if not isinstance(text, str):
            raise self._unreadable()
        return ChatResult(text=text, usage=usage, model_id=self._served_model(payload))
