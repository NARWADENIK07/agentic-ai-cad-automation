"""Dependencies injected into the graph nodes."""

from __future__ import annotations

from dataclasses import dataclass

from llm_gateway import LLMGateway

MAX_CLARIFICATION_ROUNDS = 3
MIN_INTENT_CONFIDENCE = 0.5


@dataclass(frozen=True)
class AgentDeps:
    """``gateway`` is the only way a node reaches a model."""

    gateway: LLMGateway
    max_clarification_rounds: int = MAX_CLARIFICATION_ROUNDS
    min_intent_confidence: float = MIN_INTENT_CONFIDENCE
