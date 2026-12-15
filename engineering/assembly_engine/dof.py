"""Degrees of freedom of an assembly, computed from its joints (F23, ADR D-034).

FreeCAD 1.1.4 does not expose degrees of freedom (spike, F23 spec). They are therefore
**computed**, and every result says so: ``method`` is always ``"computed"``. The count is

    6 x (components that are not grounded)  -  sum of the rows each joint removes

with rows: fixed 6, revolute 5, slider 5. It assumes the joints are independent, so a
negative result means redundant or conflicting joints (``status: over_constrained``) and the
number is then **not** a physical count. A joint between two grounded components removes
nothing from any free component; its rows are listed as ``redundant_rows``. Suppressed
components and joints are ignored. The caller must still compare the measured pose and the
solver code (see ``verify``): this count never proves that the solver succeeded.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable
from typing import Any

JOINT_ROWS: dict[str, int] = {"fixed": 6, "revolute": 5, "slider": 5}
METHOD = "computed"
ASSUMPTION = (
    "Computed from the joint types, assuming the joints are independent. FreeCAD does not report "
    "degrees of freedom, so this is not a solver result."
)


def compute_dof(
    components: Iterable[dict[str, Any]], joints: Iterable[dict[str, Any]]
) -> dict[str, Any]:
    """Return ``{method, total, raw, status, floating, redundant_rows, assumption, per_joint}``.

    ``components``: dicts with ``id``, ``grounded``, optional ``suppressed``.
    ``joints``: dicts with ``id``, ``type``, ``component_a``, ``component_b``, optional ``suppressed``.
    ``total`` never goes below 0; ``raw`` may. ``floating`` lists free components that no chain of
    joints connects to a grounded component (they have all 6 free degrees of freedom).
    """
    comps = {c["id"]: c for c in components if not c.get("suppressed")}
    grounded = {i for i, c in comps.items() if c.get("grounded")}
    free = [i for i in comps if i not in grounded]
    active = [
        j
        for j in joints
        if not j.get("suppressed")
        and j["component_a"] in comps
        and j["component_b"] in comps
    ]
    removed = 0
    redundant = 0
    per_joint: list[dict[str, Any]] = []
    for j in active:
        rows = JOINT_ROWS[j["type"]]
        both_ground = j["component_a"] in grounded and j["component_b"] in grounded
        if both_ground:
            redundant += rows
        else:
            removed += rows
        per_joint.append(
            {"id": j["id"], "type": j["type"], "rows": rows, "redundant": both_ground}
        )
    raw = 6 * len(free) - removed
    # connectivity to ground through joints
    graph: dict[str, set[str]] = {i: set() for i in comps}
    for j in active:
        graph[j["component_a"]].add(j["component_b"])
        graph[j["component_b"]].add(j["component_a"])
    seen = set(grounded)
    queue = deque(grounded)
    while queue:
        for nxt in graph[queue.popleft()]:
            if nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    floating = sorted(i for i in free if i not in seen)
    if raw < 0 or redundant:
        status = "over_constrained"
    elif raw == 0:
        status = "fully_constrained"
    else:
        status = "under_constrained"
    return {
        "method": METHOD,
        "total": max(raw, 0),
        "raw": raw,
        "status": status,
        "floating": floating,
        "redundant_rows": redundant,
        "per_joint": per_joint,
        "assumption": ASSUMPTION,
    }
