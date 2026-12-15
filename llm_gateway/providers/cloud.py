"""Cloud provider stubs (F08).

They exist so configuration, the privacy gate and error handling can be
exercised. Without the API key in the environment they fail with a clear,
non-retryable ``LLM_UNAVAILABLE``. A real call is not implemented yet.
Keys are read from the environment only, never from config files.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Any

from common.errors import CADError, ErrorCode
from llm_gateway.models import ChatResult, Message, ModelInfo


class _CloudStub:
    provider_id = "cloud"
    default_key_env = ""

    def __init__(
        self,
        *,
        model: str,
        context_size: int = 200_000,
        api_key_env: str | None = None,
        environ: Mapping[str, str] | None = None,
    ) -> None:
        self._key_env = api_key_env or self.default_key_env
        self._environ = environ if environ is not None else os.environ
        self._info = ModelInfo(
            provider_id=self.provider_id,
            model_id=model,
            context_size=context_size,
            is_local=False,
        )

    @property
    def info(self) -> ModelInfo:
        return self._info

    @property
    def configured(self) -> bool:
        """True when the key environment variable is set and non-empty."""
        return bool(self._environ.get(self._key_env))

    def chat(
        self,
        messages: list[Message],
        *,
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.0,
        timeout_seconds: float = 60.0,
    ) -> ChatResult:
        if any(m.images for m in messages):
            raise CADError(
                ErrorCode.CAPABILITY_UNSUPPORTED,
                f"{self.provider_id} does not read images here.",
                retryable=False,
                details={"provider": self.provider_id, "reason": "images_unsupported"},
            )
        if not self.configured:
            raise CADError(
                ErrorCode.LLM_UNAVAILABLE,
                f"{self.provider_id} is not configured: set the {self._key_env} environment variable.",
                retryable=False,
                details={"provider": self.provider_id, "reason": "not_configured"},
            )
        raise CADError(
            ErrorCode.LLM_UNAVAILABLE,
            f"The {self.provider_id} provider is not implemented yet.",
            retryable=False,
            details={"provider": self.provider_id, "reason": "not_implemented"},
        )


class AnthropicProvider(_CloudStub):
    """Stub for Anthropic models."""

    provider_id = "anthropic"
    default_key_env = "ANTHROPIC_API_KEY"


class OpenAIProvider(_CloudStub):
    """Stub for OpenAI models."""

    provider_id = "openai"
    default_key_env = "OPENAI_API_KEY"
