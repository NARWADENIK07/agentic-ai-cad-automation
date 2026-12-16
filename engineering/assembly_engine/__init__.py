"""Assembly intelligence (F23). Pure: no CAD library, no database, no FreeCAD process.

* ``dof``: degrees of freedom **computed** from the joint vocabulary (the CAD does not expose them).
* ``interference``: the verdict rule for the overlap of placed solids, and the label it must carry.
* ``verify``: independent checks of a measured assembly (joint gap, solver code, grounding).
* ``boxes``: axis-aligned box math used by the mock adapter.
* ``risk``: the C12 risk of an assembly plan.
"""

from engineering.assembly_engine.dof import JOINT_ROWS, compute_dof
from engineering.assembly_engine.interference import (
    INTERFERENCE_LABEL,
    INTERFERENCE_NOTE,
    assess_interference,
    is_interference,
)
from engineering.assembly_engine.risk import assembly_plan_risk
from engineering.assembly_engine.verify import face_check, joint_checks, solver_check

__all__ = [
    "INTERFERENCE_LABEL",
    "INTERFERENCE_NOTE",
    "JOINT_ROWS",
    "assembly_plan_risk",
    "assess_interference",
    "compute_dof",
    "is_interference",
    "face_check",
    "joint_checks",
    "solver_check",
]
