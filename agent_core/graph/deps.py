"""Dependencies injected into the graph nodes."""

from __future__ import annotations

from dataclasses import dataclass

from agent_core.changes import ChangeGateway
from agent_core.execution.deps import ExecutionDeps
from agent_core.knowledge_hints import KnowledgeSource
from llm_gateway import LLMGateway

MAX_CLARIFICATION_ROUNDS = 3
MIN_INTENT_CONFIDENCE = 0.5


@dataclass(frozen=True)
class AgentDeps:
    """``gateway`` is the only way a node reaches a model. ``execution`` adds the F10 half of the graph."""

    gateway: LLMGateway
    execution: ExecutionDeps | None = (
        None  # None: the graph stops after the requirements (F09 behaviour)
    )
    changes: ChangeGateway | None = (
        None  # F21: set to let the agent modify existing documents
    )
    knowledge: KnowledgeSource | None = (
        None  # F26: display-only hints under clarification questions
    )
    hint_floor: float = 0.2  # minimum similarity for a passage to be shown
    max_edit_rounds: int = 3
    max_clarification_rounds: int = MAX_CLARIFICATION_ROUNDS
    min_intent_confidence: float = MIN_INTENT_CONFIDENCE
    whole_parts: bool = False  # F39: the release switch of the model for new shapes (D-103, release gate)
