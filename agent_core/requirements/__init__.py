"""Requirement fields, source verification, completeness rules and answer parsing.

Pure code: no LLM, no I/O. Every value kept here has a verified source.
"""

from agent_core.requirements.answers import apply_answers
from agent_core.requirements.fields import FIELDS, INTENTS, FieldSpec, IntentSpec, Kind
from agent_core.requirements.models import MissingItem, Requirement
from agent_core.requirements.rules import find_missing
from agent_core.requirements.verify import (
    ExtractedField,
    ExtractionResult,
    build_requirements,
)

__all__ = [
    "FIELDS",
    "INTENTS",
    "ExtractedField",
    "ExtractionResult",
    "FieldSpec",
    "IntentSpec",
    "Kind",
    "MissingItem",
    "Requirement",
    "apply_answers",
    "build_requirements",
    "find_missing",
]
