"""Graph nodes. Each ``make_*`` returns a function ``state -> partial state update``."""

from agent_core.graph.nodes.answer import make_answer_question
from agent_core.graph.nodes.changes import (
    make_apply_change,
    make_change_approval,
    make_prepare_change,
)
from agent_core.graph.nodes.clarify import make_clarify
from agent_core.graph.nodes.classify import make_classify_intent
from agent_core.graph.nodes.drafting import (
    make_check_ir,
    make_clarify_ir,
    make_draft_ir,
)
from agent_core.graph.nodes.drawing import (
    make_confirm_drawing,
    merge_drawing_requirements,
)
from agent_core.graph.nodes.extract import make_extract_requirements
from agent_core.graph.nodes.planning import (
    make_approval,
    make_build_cad_ir,
    make_capability_check,
    make_plan,
    make_policy_check,
)
from agent_core.graph.nodes.running import (
    make_artifacts,
    make_execute,
    make_inspect,
    make_recover,
    make_report,
    make_validate_model,
)
from agent_core.graph.nodes.validate import make_validate_requirements

__all__ = [
    "make_answer_question",
    "make_apply_change",
    "make_change_approval",
    "make_prepare_change",
    "make_approval",
    "make_artifacts",
    "make_build_cad_ir",
    "make_capability_check",
    "make_check_ir",
    "make_clarify",
    "make_clarify_ir",
    "make_confirm_drawing",
    "make_draft_ir",
    "merge_drawing_requirements",
    "make_classify_intent",
    "make_execute",
    "make_extract_requirements",
    "make_inspect",
    "make_plan",
    "make_policy_check",
    "make_recover",
    "make_report",
    "make_validate_model",
    "make_validate_requirements",
]
