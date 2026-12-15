"""Rule packs (F26, ADR D-037): YAML files of configured checks, evaluated by code on measured numbers.

A pack states limits that the project's owners chose. A result is a *configured check*, never a statement of compliance,
safety or manufacturability (C14). The check vocabulary is closed: there are no expressions, scripts or formulas.
"""

from engineering.rule_packs.evaluate import RuleContext, evaluate_packs
from engineering.rule_packs.models import CHECKS, RulePack
from engineering.rule_packs.parse import MAX_PACK_BYTES, MAX_RULES, parse_pack

__all__ = [
    "CHECKS",
    "MAX_PACK_BYTES",
    "MAX_RULES",
    "RuleContext",
    "RulePack",
    "evaluate_packs",
    "parse_pack",
]
