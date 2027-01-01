"""Load ``configs/model_providers.yaml`` and build a gateway (F08).

Only environment variable *names* appear in the file; keys are read from the
environment when a cloud provider is used. Select the provider with the
``default_provider`` key, or the ``CADSTUDIO_LLM_PROVIDER`` environment variable.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

import httpx
import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from common.config import PROJECT_ROOT
from common.errors import CADError, ErrorCode
from llm_gateway.models import Price, PrivacyPolicy, RetryPolicy
from llm_gateway.providers import (
    AnthropicProvider,
    LLMProvider,
    OllamaProvider,
    OpenAICompatibleProvider,
    OpenAIProvider,
)
from llm_gateway.service import LLMGateway

DEFAULT_PROVIDERS_FILE: Path = PROJECT_ROOT / "configs" / "model_providers.yaml"
PROVIDER_ENV_VAR = "CADSTUDIO_LLM_PROVIDER"


_CLOUD_ONLY = ("api_key_env", "max_output_tokens", "effort", "vision")
_OPENAI_ONLY = ("send_temperature", "output_limit_field", "structured_output")


class ProviderEntry(BaseModel):
    """One provider block. A setting that the kind does not know is refused, not ignored."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["ollama", "anthropic", "openai", "openai_compatible"]
    model: str
    context_size: int | None = Field(default=None, gt=0)
    base_url: str | None = None
    api_key_env: str | None = None
    max_output_tokens: int | None = Field(
        default=None, gt=0, description="Limit per call, thinking included."
    )
    effort: (
        Literal["none", "minimal", "low", "medium", "high", "xhigh", "max"] | None
    ) = None
    vision: bool = Field(
        default=False, description="True lets images leave this machine."
    )
    send_temperature: bool = False
    output_limit_field: Literal["max_tokens", "max_completion_tokens"] | None = None
    structured_output: Literal["json_schema", "json_object"] | None = None
    price: Price | None = None
    whole_parts: bool = Field(
        default=False,
        description="Release of this model for new shapes (F39). Only after all conditions of D-103 are met.",
    )

    @model_validator(mode="after")
    def _settings_fit_the_kind(self) -> ProviderEntry:
        refused = {
            "ollama": _CLOUD_ONLY + _OPENAI_ONLY,
            "anthropic": _OPENAI_ONLY,
        }.get(self.kind, ())
        wrong = sorted(self.model_fields_set & set(refused))
        if wrong:
            raise ValueError(f"not a setting of {self.kind}: {', '.join(wrong)}")
        if self.kind == "openai_compatible" and not self.base_url:
            raise ValueError("openai_compatible needs a base_url")
        return self


class ProvidersConfig(BaseModel):
    """Whole file."""

    model_config = ConfigDict(extra="forbid")

    default_provider: str
    privacy: PrivacyPolicy = Field(default_factory=PrivacyPolicy)
    retry: RetryPolicy = Field(default_factory=RetryPolicy)
    timeout_seconds: float = Field(default=60.0, gt=0)
    providers: dict[str, ProviderEntry]


def load_providers_config(path: Path | None = None) -> ProvidersConfig:
    """Read and validate the YAML file. Raises ``CADError(INVALID_PARAMETERS)``."""
    file = path or DEFAULT_PROVIDERS_FILE
    try:
        raw = yaml.safe_load(file.read_text(encoding="utf-8"))
        return ProvidersConfig.model_validate(raw)
    except (OSError, yaml.YAMLError, ValidationError) as exc:
        raise CADError(
            ErrorCode.INVALID_PARAMETERS,
            "The LLM provider configuration is invalid.",
            details={"file": file.name, "reason": type(exc).__name__},
        ) from exc


def build_provider(
    name: str,
    config: ProvidersConfig,
    *,
    environ: Mapping[str, str] | None = None,
    transport: httpx.BaseTransport | None = None,
) -> LLMProvider:
    """Create the provider called ``name`` from the config."""
    entry = config.providers.get(name)
    if entry is None:
        raise CADError(
            ErrorCode.INVALID_PARAMETERS,
            f"Unknown LLM provider '{name}'.",
            details={"known": sorted(config.providers)},
        )
    if entry.kind == "ollama":
        return OllamaProvider(
            provider_id=name,
            model=entry.model,
            base_url=entry.base_url or "http://localhost:11434",
            context_size=entry.context_size or 8192,
            transport=transport,
        )
    options: dict[str, Any] = {
        "model": entry.model,
        "provider_id": name,
        "context_size": entry.context_size or 200_000,
        "environ": environ,
        "transport": transport,
        "vision": entry.vision,
    }
    for key in (
        "base_url",
        "api_key_env",
        "max_output_tokens",
        "effort",
        "output_limit_field",
        "structured_output",
    ):
        if getattr(entry, key) is not None:
            options[key] = getattr(entry, key)
    if entry.kind == "anthropic":
        return AnthropicProvider(**options)
    options["send_temperature"] = entry.send_temperature
    if entry.kind == "openai":
        return OpenAIProvider(**options)
    return OpenAICompatibleProvider(**options)


def build_gateway(
    path: Path | None = None,
    *,
    provider_name: str | None = None,
    environ: Mapping[str, str] | None = None,
    transport: httpx.BaseTransport | None = None,
) -> LLMGateway:
    """Config file -> ready gateway (privacy, retry and timeout applied)."""
    env = environ if environ is not None else os.environ
    config = load_providers_config(path)
    name = provider_name or env.get(PROVIDER_ENV_VAR) or config.default_provider
    provider = build_provider(name, config, environ=env, transport=transport)
    return LLMGateway(
        provider,
        policy=config.privacy,
        retry=config.retry,
        timeout_seconds=config.timeout_seconds,
    )
