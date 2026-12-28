"""Evaluate rule packs on measured numbers (mm). Pure code: no model, no CAD library, no ``eval``.

Input ``measured`` is the dict made by ``agent_core.execution.measure.measurements_from``: ``bbox_min_mm`` and
``bbox_max_mm`` ``(x, y, z)``, ``bbox_x|y|z``, ``hole_diameters``, ``hole_centers`` ``(x, y)``, optional ``hole_axes``.
A value that was not measured makes its check ``unmeasured``, which is never a pass. Hole numbers in check ids are 1-based,
in the order of the measured hole list.

Output follows C14 (``status`` and ``checks``) plus ``packs``, ``applied_rules`` and ``note``. Every check carries
``configured: true``, ``rule_id``, ``pack_id``, ``pack_version``, ``citation`` and ``severity``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Literal

from common.units import Quantity
from engineering.rule_packs.models import (
    NOTE,
    BBoxRule,
    CountRule,
    DiameterRule,
    EdgeRule,
    FactorLimit,
    RulePack,
    SpacingRule,
    ThicknessRule,
)


@dataclass(frozen=True)
class RuleContext:
    """What the caller knows about the part. ``outline`` is ``rectangular`` only when the plan fixes a rectangular plate."""

    intent: str | None = None
    outline: Literal["rectangular", "unknown"] = "unknown"


def _limit_mm(limit: Quantity | FactorLimit, diameter: float) -> float:
    return (
        limit.to_mm()
        if isinstance(limit, Quantity)
        else limit.factor_of_hole_diameter * diameter
    )


def _z_axis(axis: Any) -> bool:
    try:
        return abs(float(axis[2])) >= 0.999
    except (TypeError, IndexError, ValueError):
        return False


class _Builder:
    def __init__(self, pack: RulePack, rule: Any, tol: float) -> None:
        self.pack, self.rule, self.tol = pack, rule, tol
        self.checks: list[dict[str, Any]] = []

    def add(
        self,
        suffix: str,
        expected: Any,
        measured: Any,
        status: str,
        message: str,
        *,
        unit: str | None = "mm",
        **extra: Any,
    ) -> None:
        r, p = self.rule, self.pack.pack
        label = f"{r.title} (rule {r.id}, pack {p.id} v{p.version}, configured check)"
        self.checks.append(
            {
                "id": f"rule_{p.id}_{r.id}" + (f"_{suffix}" if suffix else ""),
                "type": "rule",
                "expected": expected,
                "measured": measured,
                "tolerance": self.tol,
                "unit": unit,
                "status": status,
                "message": f"{label}: {message}",
                "rule_id": r.id,
                "pack_id": p.id,
                "pack_version": p.version,
                "configured": True,
                "severity": r.severity,
                "citation": r.citation.model_dump(),
                **extra,
            }
        )

    def judged(self, ok: bool) -> str:
        return "pass" if ok else ("fail" if self.rule.severity == "fail" else "warn")

    def unmeasured(self, why: str) -> None:
        self.add("", None, None, "unmeasured", why)

    def not_applicable(self, why: str) -> None:
        self.add("", None, None, "pass", why, applicable=False)


def _xy_holes(
    measured: dict[str, Any], ctx: RuleContext
) -> tuple[list[tuple[float, float, float]], str | None]:
    """(x, y, diameter) of the measured holes, or why they cannot be used for in-plane distances."""
    centers, diameters = measured.get("hole_centers"), measured.get("hole_diameters")
    if centers is None or diameters is None:
        return [], "Holes were not measured."
    axes = measured.get("hole_axes")
    if axes is not None and not all(_z_axis(a) for a in axes):
        return [], "Some holes are not along Z, so in-plane distances are not computed."
    if axes is None and ctx.outline != "rectangular":
        return [], "Hole directions were not measured."
    return [
        (float(c[0]), float(c[1]), float(d))
        for c, d in zip(centers, diameters, strict=True)
    ], None


def _edge(
    b: _Builder, rule: EdgeRule, measured: dict[str, Any], ctx: RuleContext
) -> None:
    lo, hi = measured.get("bbox_min_mm"), measured.get("bbox_max_mm")
    if ctx.outline != "rectangular":
        return b.unmeasured(
            "The outline is not known to be rectangular, so the edge distance is not computed."
        )
    if lo is None or hi is None:
        return b.unmeasured("The bounding box was not measured.")
    holes, why = _xy_holes(measured, ctx)
    if why:
        return b.unmeasured(why)
    if not holes:
        return b.not_applicable("There are no holes to check.")
    for k, (x, y, d) in enumerate(holes, start=1):
        dist = min(x - lo[0], hi[0] - x, y - lo[1], hi[1] - y) - d / 2
        limit = _limit_mm(rule.params.min, d)
        b.add(
            str(k),
            round(limit, 6),
            round(dist, 6),
            b.judged(dist >= limit - b.tol),
            f"hole {k} is {dist:.3f} mm from the nearest edge, the configured minimum is {limit:.3f} mm.",
            hole=k,
        )


def _spacing(
    b: _Builder, rule: SpacingRule, measured: dict[str, Any], ctx: RuleContext
) -> None:
    holes, why = _xy_holes(measured, ctx)
    if why:
        return b.unmeasured(why)
    if len(holes) < 2:
        return b.not_applicable("There are fewer than two holes.")
    worst: tuple[float, float, int, int] | None = None  # (margin, gap, i, j)
    for i in range(len(holes)):
        for j in range(i + 1, len(holes)):
            (x1, y1, d1), (x2, y2, d2) = holes[i], holes[j]
            if math.hypot(x1 - x2, y1 - y2) <= b.tol:
                continue  # bores on one axis (all holes here are along Z): no wall between them in the plane
            gap = math.hypot(x1 - x2, y1 - y2) - (d1 + d2) / 2
            margin = gap - _limit_mm(rule.params.min, max(d1, d2))
            if worst is None or margin < worst[0]:
                worst = (margin, gap, i + 1, j + 1)
    if worst is None:
        return b.not_applicable("All holes are on one axis.")
    margin, gap, i, j = worst
    limit = gap - margin
    b.add(
        "",
        round(limit, 6),
        round(gap, 6),
        b.judged(margin >= -b.tol),
        f"the closest pair (holes {i} and {j}) is {gap:.3f} mm apart edge to edge, the configured minimum is "
        f"{limit:.3f} mm.",
        holes=[i, j],
    )


def _range(
    b: _Builder,
    lo: Quantity | None,
    hi: Quantity | None,
    value: float,
    suffix: str,
    what: str,
    **extra: Any,
) -> None:
    lo_mm, hi_mm = (lo.to_mm() if lo else None), (hi.to_mm() if hi else None)
    ok = (lo_mm is None or value >= lo_mm - b.tol) and (
        hi_mm is None or value <= hi_mm + b.tol
    )
    bounds = (
        " to ".join(f"{v:.3f} mm" for v in (lo_mm, hi_mm) if v is not None)
        if lo_mm is not None and hi_mm is not None
        else (
            f"at least {lo_mm:.3f} mm"
            if lo_mm is not None
            else f"at most {hi_mm:.3f} mm"
        )
    )
    b.add(
        suffix,
        {"min": lo_mm, "max": hi_mm},
        round(value, 6),
        b.judged(ok),
        f"{what} is {value:.3f} mm, the configured range is {bounds}.",
        **extra,
    )


def _diameters(
    b: _Builder, rule: DiameterRule, measured: dict[str, Any], ctx: RuleContext
) -> None:
    diameters = measured.get("hole_diameters")
    if diameters is None:
        return b.unmeasured("Holes were not measured.")
    if not diameters:
        return b.not_applicable("There are no holes to check.")
    for k, d in enumerate(diameters, start=1):
        _range(
            b,
            rule.params.min,
            rule.params.max,
            float(d),
            str(k),
            f"hole {k} diameter",
            hole=k,
        )


def _thickness(
    b: _Builder, rule: ThicknessRule, measured: dict[str, Any], ctx: RuleContext
) -> None:
    if ctx.outline != "rectangular":
        return b.unmeasured("The plate thickness direction is not known for this part.")
    if "bbox_z" not in measured:
        return b.unmeasured("The bounding box was not measured.")
    _range(
        b,
        rule.params.min,
        rule.params.max,
        float(measured["bbox_z"]),
        "",
        "plate thickness",
    )


def _bbox(
    b: _Builder, rule: BBoxRule, measured: dict[str, Any], ctx: RuleContext
) -> None:
    for axis in ("x", "y", "z"):
        limit = getattr(rule.params, axis)
        if limit is None:
            continue
        if f"bbox_{axis}" not in measured:
            b.add(
                axis,
                limit.to_mm(),
                None,
                "unmeasured",
                f"the {axis.upper()} size was not measured.",
            )
            continue
        size, cap = float(measured[f"bbox_{axis}"]), limit.to_mm()
        b.add(
            axis,
            cap,
            round(size, 6),
            b.judged(size <= cap + b.tol),
            f"the {axis.upper()} size is {size:.3f} mm, the configured maximum is {cap:.3f} mm.",
        )


def _count(
    b: _Builder, rule: CountRule, measured: dict[str, Any], ctx: RuleContext
) -> None:
    if "hole_count" not in measured:
        return b.unmeasured("Holes were not counted.")
    n = int(measured["hole_count"])
    b.add(
        "",
        rule.params.max,
        n,
        b.judged(n <= rule.params.max),
        f"the part has {n} holes, the configured maximum is {rule.params.max}.",
        unit=None,
    )


_HANDLERS = {
    EdgeRule: _edge,
    SpacingRule: _spacing,
    DiameterRule: _diameters,
    ThicknessRule: _thickness,
    BBoxRule: _bbox,
    CountRule: _count,
}


def evaluate_packs(
    packs: list[RulePack],
    measured: dict[str, Any],
    context: RuleContext | None = None,
    tolerance_mm: float = 0.01,
) -> dict[str, Any]:
    """Run every applicable rule of every pack.

    Returns ``{"status": pass|warn|fail, "checks": [...], "packs": [{id, version}], "applied_rules": n, "note": ...}``.
    Overall ``fail`` needs a violated ``severity: fail`` rule; a violated ``warn`` rule or an unmeasured check gives ``warn``.
    """
    ctx = context or RuleContext()
    checks: list[dict[str, Any]] = []
    applied = 0
    for pack in packs:
        for rule in pack.rules:
            if (
                rule.applies_to.intent is not None
                and rule.applies_to.intent != ctx.intent
            ):
                continue
            applied += 1
            builder = _Builder(pack, rule, tolerance_mm)
            _HANDLERS[type(rule)](builder, rule, measured, ctx)
            checks += builder.checks
    statuses = {c["status"] for c in checks}
    status = (
        "fail"
        if "fail" in statuses
        else "warn"
        if statuses & {"warn", "unmeasured"}
        else "pass"
    )
    return {
        "status": status,
        "checks": checks,
        "applied_rules": applied,
        "note": NOTE,
        "packs": [{"id": p.pack.id, "version": p.pack.version} for p in packs],
    }
