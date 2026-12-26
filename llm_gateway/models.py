"""Typed models shared by every LLM provider (F08).

Token counts are plain integers (tokens). Timeouts are seconds.
"""

from __future__ import annotations

import json
import math
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ImagePart(BaseModel):
    """An image sent with a message (F25): raw PNG or JPEG bytes. No URLs and no file paths, ever."""

    model_config = ConfigDict(extra="forbid", frozen=True, repr=False)

    media_type: Literal["image/png", "image/jpeg"]
    data: bytes = Field(min_length=8, max_length=20 * 1024 * 1024)

    def __repr__(self) -> str:  # never print the bytes
        return f"ImagePart({self.media_type}, {len(self.data)} bytes)"


class Message(BaseModel):
    """One chat message. ``images`` is only for providers that read them (F25); others refuse the call."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    role: Literal["system", "user", "assistant"]
    content: str
    images: tuple[ImagePart, ...] = ()


class ModelInfo(BaseModel):
    """Static facts about a configured model."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    provider_id: str
    model_id: str
    context_size: int = Field(gt=0, description="Context window, tokens.")
    is_local: bool = Field(description="True when prompts never leave this machine.")


class Usage(BaseModel):
    """Token usage of one or more calls."""

    model_config = ConfigDict(extra="forbid")

    prompt_tokens: int = 0
    completion_tokens: int = 0
    calls: int = 0

    def add(self, other: Usage) -> Usage:
        """Return the sum of two usages."""
        return Usage(
            prompt_tokens=self.prompt_tokens + other.prompt_tokens,
            completion_tokens=self.completion_tokens + other.completion_tokens,
            calls=self.calls + other.calls,
        )


class Price(BaseModel):
    """List price of a model, US dollars per million tokens, as read on ``as_of``. Long-prompt rates are not modelled."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    input_usd_per_mtok: float = Field(ge=0)
    output_usd_per_mtok: float = Field(ge=0)
    as_of: date

    def cost_microusd(self, usage: Usage) -> int:
        """Cost of ``usage`` in millionths of a US dollar, rounded up."""
        cost = (
            usage.prompt_tokens * self.input_usd_per_mtok
            + usage.completion_tokens * self.output_usd_per_mtok
        )
        return math.ceil(round(cost, 6))


class ChatResult(BaseModel):
    """Raw answer of a provider."""

    model_config = ConfigDict(extra="forbid")

    text: str
    usage: Usage = Field(default_factory=lambda: Usage(calls=1))
    model_id: str = ""


class StructuredResult(BaseModel):
    """A validated structured answer."""

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)

    value: Any = Field(description="Instance of the requested Pydantic model.")
    usage: Usage
    repaired: bool = Field(
        default=False, description="True when the repair attempt was needed."
    )


class PrivacyPolicy(BaseModel):
    """Project policy for data leaving the machine."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    allow_external_data_transfer: bool = False
    log_content: bool = Field(
        default=False, description="Log redacted prompts and responses."
    )


class RetryPolicy(BaseModel):
    """Bounded retries for transient errors only."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    max_attempts: int = Field(
        default=3, ge=1, le=10, description="Total tries, first included."
    )
    backoff_seconds: float = Field(
        default=0.5, ge=0, description="Delay before retry 2; doubles."
    )
    max_backoff_seconds: float = Field(default=8.0, ge=0)


def worst_case_usage(
    messages: list[Message], json_schema: dict[str, Any] | None, max_output_tokens: int
) -> Usage:
    """More tokens than one call can use: two bytes per input token, and the whole output limit."""
    text = "".join(m.content for m in messages) + json.dumps(json_schema or {})
    images = sum(len(m.images) for m in messages)
    return Usage(
        prompt_tokens=len(text.encode()) // 2 + 1000 + 5000 * images,
        completion_tokens=max_output_tokens,
    )
