"""C12 risk of an assembly plan (F23, user decision at go-ahead).

* ``inspect_assembly``, ``check_interference``: ``read``.
* A plan that only builds a **new** assembly document (``create_assembly`` first): ``low``.
* Any ``insert_component``, ``place_component`` or ``add_joint`` aimed at an **existing** assembly
  (the plan does not start with ``create_assembly``): ``high``, because it changes the whole assembly.
"""

from __future__ import annotations

from collections.abc import Sequence

_READ = frozenset({"inspect_assembly", "check_interference"})
_EDIT = frozenset({"insert_component", "place_component", "add_joint"})


def assembly_plan_risk(operations: Sequence[str]) -> str:
    """Risk (``read | low | high``) of the ordered operation names of an assembly plan."""
    names = list(operations)
    if names and all(n in _READ for n in names):
        return "read"
    creates = bool(names) and names[0] == "create_assembly"
    if any(n in _EDIT for n in names) and not creates:
        return "high"
    return "low"
