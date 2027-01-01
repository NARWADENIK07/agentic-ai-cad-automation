"""The plan of a whole part (F39 step 3): the plan of every part, plus what was assumed, agreed and said in words, and
what the finished part has to measure. What could not be worked out stays in the plan without a value, and the plan says
so before the approval."""

from __future__ import annotations

from typing import Any

from agent_core.drafting.measures import Bore, Measures
from agent_core.planning.plan import (
    ExecutionPlan,
    PlanExpectation,
    PlanHole,
    PlanParameter,
    _describe_shaped_hole,
    _n,
    build_plan,
)
from cad_ir import PartIR
from cad_ir.translators.to_operations import TranslationReport
from common.config import Tolerances

_DIGITS = 6  # as an inspection reports places


def expectations_of(found: Measures) -> list[PlanExpectation]:
    """What the inspection of the finished part is compared with. ``expected`` is None where nothing was worked out."""
    tol = Tolerances()

    def one(type_: str, expected: float | None, unit: str | None, tolerance: float, id_: str = "", **more: Any) -> PlanExpectation:  # fmt: skip
        value = None if expected is None else round(expected, _DIGITS)
        return PlanExpectation(id=f"exp_{id_ or type_}", type=type_, expected=value, unit=unit, tolerance=tolerance, **more)  # fmt: skip

    if found.size is None:
        out = [one("outer_size", None, "mm", tol.linear_mm)]
    else:
        out = [one(f"bbox_{a}", s, "mm", tol.linear_mm) for a, s in zip("xyz", found.size, strict=True)]  # fmt: skip
    out.append(one("solid_count", 1, None, 0))
    volume = found.volume
    out.append(one("volume", volume, "mm^3", (volume or 0.0) * tol.volume_relative))
    if found.holes is None:
        return [*out, one("hole_group", None, "mm", tol.linear_mm, "holes")]
    groups: dict[tuple[float, str], list[PlanHole]] = {}
    for h in found.holes:
        x, y, z = (round(v, _DIGITS) + 0.0 for v in h.at)
        hole = PlanHole(at=(x, y, z), depth=round(h.depth, _DIGITS))
        groups.setdefault((round(h.diameter, _DIGITS), h.axis), []).append(hole)
    for i, ((d, axis), holes) in enumerate(groups.items(), 1):
        out.append(one("hole_group", d, "mm", tol.linear_mm, f"holes_{i}", axis=axis, holes=holes))  # fmt: skip
    return [*out, one("hole_total", len(found.holes), None, 0)]


def _on_one_axis(a: Bore, b: Bore) -> bool:
    return (
        a.axis == b.axis
        and not (a.hollow or b.hollow)
        and all(
            abs(p - q) <= 1e-6
            for c, p, q in zip("XYZ", a.at, b.at, strict=True)
            if c != a.axis
        )  # fmt: skip
    )


def _in_words(found: Measures) -> list[str]:
    """The same for the person who approves."""
    later = "so after the build it is shown as not measured."
    out = [
        "Outer size " + " × ".join(_n(round(s, 4)) for s in found.size) + " mm."
        if found.size
        else f"The outer size could not be worked out, {later}"
    ]
    if found.holes is None:
        out.append(f"The holes touch something else. Their exact walls could not be worked out, {later}")  # fmt: skip
    else:
        sizes: dict[float, int] = {}
        for h in found.holes:
            if not h.hollow:
                d = round(h.diameter, 4)
                sizes[d] = sizes.get(d, 0) + 1
        out += [f"{n} hole{'s' if n > 1 else ''} of diameter {_n(d)} mm." for d, n in sizes.items()]  # fmt: skip
        if any(_on_one_axis(a, b) for i, a in enumerate(found.holes) for b in found.holes[:i]):  # fmt: skip
            out.append(
                "A counterbore counts as a hole of its own, and so does each wall that a hole goes through."
            )
    out.append(
        f"Volume {found.volume:.1f} mm^3."
        if found.volume is not None
        else f"The volume could not be worked out, {later}"
    )
    return out


def build_part_plan(
    ir: PartIR, report: TranslationReport, *, measures: Measures, **kwargs: Any
) -> ExecutionPlan:
    """``build_plan`` for a part that ``agent_core.drafting`` made. ``ir.metadata`` holds the sentences."""
    plan = build_plan(ir, report, **kwargs)
    origin = ir.coordinate_systems[0].origin
    assumed: list[str] = list(ir.metadata.get("assumed", []))
    # Each default value of a draft has its own sentence in ``assumed``. Anything else unconfirmed is still shown.
    defaults = {p.id for p in ir.parameters if p.source == "default"}
    others = [
        f"{p.name} ({p.id}) is not confirmed."
        for p in ir.parameters
        if not p.confirmed and p.id not in defaults
    ]
    if defaults and not assumed:
        others.append("A value was assumed.")
    steps = [
        step.model_copy(
            update={
                "description": _describe_shaped_hole(step.params).replace(
                    " mm.", f" mm from the {origin}.", 1
                )
            }
        )
        if step.operation == "add_hole"
        else step
        for step in plan.steps
    ]
    words = [
        PlanParameter(
            id=w["id"], name=w["name"], value=None, unit="", text=w["text"], source="user", confirmed=True
        )
        for w in ir.metadata.get("stated", [])
    ]  # fmt: skip
    return plan.model_copy(
        update={
            "expectations": expectations_of(measures),
            "expected_outputs": [
                plan.expected_outputs[0],
                *_in_words(measures),
                *plan.expected_outputs[1:],
            ],
            "parameters": [*plan.parameters, *words],
            "steps": steps,
            "assumptions": [*assumed, *others],
            "conventions": list(ir.metadata.get("conventions", [])),
        }
    )
