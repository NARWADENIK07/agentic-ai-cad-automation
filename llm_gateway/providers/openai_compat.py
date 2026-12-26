"""OpenAI-compatible chat completions over HTTP (F36): OpenAI itself, other hosts, and local servers such as vLLM.

``POST {base_url}/chat/completions``. The model counts as local only when the address is this machine, whatever the
configuration says. Servers differ in three points, which are settings: the name of the output limit, whether a
temperature is accepted, and whether a JSON schema is.
"""

from __future__ import annotations

import base64
import json
import re
from typing import Any, Literal

from llm_gateway.models import ChatResult, Message, Usage
from llm_gateway.providers._http import HttpProvider, tokens
from llm_gateway.providers.ollama import is_loopback_url
from llm_gateway.schema import strict_schema


def _wire(message: Message) -> dict[str, Any]:
    if not message.images:
        return {"role": message.role, "content": message.content}
    parts: list[dict[str, Any]] = [
        {
            "type": "image_url",
            "image_url": {
                "url": f"data:{i.media_type};base64,{base64.b64encode(i.data).decode('ascii')}"
            },
        }
        for i in message.images
    ]
    parts.append({"type": "text", "text": message.content})
    return {"role": message.role, "content": parts}


class OpenAICompatibleProvider(HttpProvider):
    """Chat against any server with the OpenAI chat completions interface."""

    kind_name = "The model server"

    def __init__(
        self,
        *,
        model: str,
        base_url: str,
        provider_id: str = "openai_compatible",
        send_temperature: bool = False,
        output_limit_field: Literal[
            "max_tokens", "max_completion_tokens"
        ] = "max_completion_tokens",
        structured_output: Literal["json_schema", "json_object"] = "json_schema",
        **options: Any,
    ) -> None:
        super().__init__(
            model=model,
            base_url=base_url,
            is_local=is_loopback_url(base_url),
            provider_id=provider_id,
            **options,
        )
        self._send_temperature = send_temperature
        self._output_limit_field = output_limit_field
        self._structured_output = structured_output

    def _extra(self) -> dict[str, Any]:
        """Fields that only one vendor knows."""
        return {}

    def chat(
        self,
        messages: list[Message],
        *,
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.0,
        timeout_seconds: float = 60.0,
    ) -> ChatResult:
        """One call. ``temperature`` is sent only when the configuration allows it."""
        self._check_images(messages)
        key = self._key()
        wire = [_wire(m) for m in messages]
        body: dict[str, Any] = {
            "model": self._info.model_id,
            "messages": wire,
            self._output_limit_field: self._max_output_tokens,
            **self._extra(),
        }
        if self._send_temperature:
            body["temperature"] = temperature
        if self._effort is not None:
            body["reasoning_effort"] = self._effort
        if json_schema is not None:
            strict = strict_schema(json_schema)
            if self._structured_output == "json_schema":
                name = re.sub(r"[^A-Za-z0-9_-]", "_", json_schema.get("title", ""))
                body["response_format"] = {
                    "type": "json_schema",
                    "json_schema": {
                        "name": name.strip("_")[:64] or "answer",
                        "strict": True,
                        "schema": strict,
                    },
                }
            else:
                body["response_format"] = {"type": "json_object"}
                rule = (
                    "Reply with one JSON object that matches this JSON schema:\n"
                    + json.dumps(strict)
                )
                if wire and wire[0]["role"] == "system":
                    wire[0]["content"] = f"{messages[0].content}\n\n{rule}"
                else:
                    wire.insert(0, {"role": "system", "content": rule})
        payload = self._post(
            "/chat/completions",
            body,
            {"authorization": f"Bearer {key}"} if key else {},
            timeout_seconds,
        )
        usage = Usage(
            prompt_tokens=tokens(payload.get("usage"), "prompt_tokens"),
            completion_tokens=tokens(payload.get("usage"), "completion_tokens"),
            calls=1,
        )
        try:
            choice = payload["choices"][0]
            finish, answer = choice.get("finish_reason"), choice["message"]
            text, refusal = answer.get("content"), answer.get("refusal")
        except (KeyError, TypeError, IndexError, AttributeError):
            raise self._unreadable() from None
        if refusal or finish == "content_filter":
            raise self._no_answer("model_refused", usage)
        if finish == "length":
            raise self._no_answer("output_truncated", usage)
        if not isinstance(text, str):
            raise self._unreadable()
        return ChatResult(text=text, usage=usage, model_id=self._served_model(payload))


class OpenAIProvider(OpenAICompatibleProvider):
    """OpenAI's own API."""

    kind_name = "OpenAI"
    default_key_env = "OPENAI_API_KEY"

    def __init__(
        self,
        *,
        model: str,
        base_url: str = "https://api.openai.com/v1",
        provider_id: str = "openai",
        **options: Any,
    ) -> None:
        super().__init__(
            model=model, base_url=base_url, provider_id=provider_id, **options
        )

    def _extra(self) -> dict[str, Any]:
        return {"store": False}  # do not keep the exchange in the account
