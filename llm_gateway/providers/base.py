"""The provider protocol (F08).

A provider performs one model call. It never retries, never repairs output and
never decides privacy: the gateway does. Failures are raised as ``CADError``
with code ``LLM_UNAVAILABLE``; ``retryable=True`` marks transient ones.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from llm_gateway.models import ChatResult, Message, ModelInfo


@runtime_checkable
class LLMProvider(Protocol):
    """One configured model behind one interface."""

    @property
    def info(self) -> ModelInfo:
        """Model id, context size and ``is_local``."""
        ...

    def chat(
        self,
        messages: list[Message],
        *,
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.0,
        timeout_seconds: float = 60.0,
    ) -> ChatResult:
        """Run one call. ``json_schema`` asks for JSON matching that schema."""
        ...
