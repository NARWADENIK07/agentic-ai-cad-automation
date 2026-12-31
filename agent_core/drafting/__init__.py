"""From a request in words to a part in CAD-IR 0.3 (F39, D-103).

A model writes a ``PartDraft``: what the request says, with its exact words, and nothing else. ``check_draft`` compares
it with the request and asks for what is not stated. ``apply_answers`` fills in the answers of the person.
``to_part_ir`` calculates the part. No model is called here and nothing is executed.
"""

from agent_core.drafting.check import DraftCheck, apply_answers, check_draft
from agent_core.drafting.format import PartDraft
from agent_core.drafting.to_part_ir import to_part_ir

__all__ = ["DraftCheck", "PartDraft", "apply_answers", "check_draft", "to_part_ir"]
