"""Old import path of the cloud providers (stubs in F08, real since F36)."""

from llm_gateway.providers.anthropic import AnthropicProvider
from llm_gateway.providers.openai_compat import OpenAIProvider

__all__ = ["AnthropicProvider", "OpenAIProvider"]
