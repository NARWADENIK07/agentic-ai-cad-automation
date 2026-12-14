"""Graph nodes. Each ``make_*`` returns a function ``state -> partial state update``."""

from agent_core.graph.nodes.clarify import make_clarify
from agent_core.graph.nodes.classify import make_classify_intent
from agent_core.graph.nodes.extract import make_extract_requirements
from agent_core.graph.nodes.validate import make_validate_requirements

__all__ = [
    "make_clarify",
    "make_classify_intent",
    "make_extract_requirements",
    "make_validate_requirements",
]
