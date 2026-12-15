"""Scripted provider for deterministic tests (F08).

Queue items, consumed one per call:

- ``str``: returned as text.
- ``dict`` / ``list`` / ``BaseModel``: returned as JSON text.
- an ``Exception`` instance: raised.
- a callable ``(messages) -> item``: called, its result handled as above.

Every call is recorded in ``calls`` (messages, schema, temperature).
"""

from __future__ import annotations

import json
from collections import deque
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

from llm_gateway.models import ChatResult, Message, ModelInfo, Usage


class FakeProviderExhausted(AssertionError):  # noqa: N818 - reads as a test failure
    """The script ran out of responses: the code under test called the model too often."""


@dataclass(frozen=True)
class RecordedCall:
    """One call seen by the fake."""

    messages: list[Message]
    json_schema: dict[str, Any] | None
    temperature: float
    timeout_seconds: float


class FakeProvider:
    """Queue-driven provider. All agent tests use it."""

    def __init__(
        self,
        responses: list[Any] | None = None,
        *,
        is_local: bool = True,
        provider_id: str = "fake",
        model_id: str = "fake-model",
        context_size: int = 8192,
    ) -> None:
        self._queue: deque[Any] = deque(responses or [])
        self._info = ModelInfo(
            provider_id=provider_id,
            model_id=model_id,
            context_size=context_size,
            is_local=is_local,
        )
        self.calls: list[RecordedCall] = []

    @property
    def info(self) -> ModelInfo:
        return self._info

    def queue(self, *items: Any) -> None:
        """Append responses to the script."""
        self._queue.extend(items)

    @property
    def remaining(self) -> int:
        """Responses not yet consumed."""
        return len(self._queue)

    def chat(
        self,
        messages: list[Message],
        *,
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.0,
        timeout_seconds: float = 60.0,
    ) -> ChatResult:
        self.calls.append(
            RecordedCall(list(messages), json_schema, temperature, timeout_seconds)
        )
        if not self._queue:
            raise FakeProviderExhausted(
                f"FakeProvider has no response for call {len(self.calls)}"
            )
        item = self._queue.popleft()
        if callable(item) and not isinstance(item, BaseModel):
            item = item(messages)
        if isinstance(item, Exception):
            raise item
        text = self._to_text(item)
        usage = Usage(
            prompt_tokens=sum(len(m.content.split()) for m in messages),
            completion_tokens=len(text.split()),
            calls=1,
        )
        return ChatResult(text=text, usage=usage, model_id=self._info.model_id)

    @staticmethod
    def _to_text(item: Any) -> str:
        if isinstance(item, str):
            return item
        if isinstance(item, BaseModel):
            return item.model_dump_json()
        return json.dumps(item)
