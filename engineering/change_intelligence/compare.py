"""Before/after comparison of two C15 inspections and assembly of the impact report."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from common.config import Tolerances
from common.errors import ErrorCode
from engineering.change_intelligence.analyzers import AnalysisContext, Analyzer, run_all
from engineering.change_intelligence.graph import affected_by_all, feature_map
from engineering.change_intelligence.models import (
    BoxDelta,
    ChangeRecord,
    Delta,
    FeatureImpact,
    GeometryDelta,
    HoleDelta,
    HoleSide,
    ImpactReport,
)


def _same(a: Any, b: Any, tol: float) -> bool:
    """Equal within ``tol``; numbers by tolerance, containers recursively, the rest exactly."""
    if isinstance(a, bool) or isinstance(b, bool):
        return a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= tol
    if isinstance(a, Mapping) and isinstance(b, Mapping):
        return a.keys() == b.keys() and all(_same(a[k], b[k], tol) for k in a)
    if (
        isinstance(a, Sequence)
        and isinstance(b, Sequence)
        and not isinstance(a, str | bytes)
    ):
        return len(a) == len(b) and all(
            _same(x, y, tol) for x, y in zip(a, b, strict=True)
        )
    return a == b


def feature_impacts(
    before: Mapping[str, Any],
    after: Mapping[str, Any],
    edited: str | Sequence[str],
    tol: Tolerances,
) -> list[FeatureImpact]:
    """Edited feature and everything downstream of it, with state and change flags.

    Flags: ``failed`` (state is ``error`` after), ``state_changed``, ``missing_after``.
    """
    edited = (edited,) if isinstance(edited, str) else tuple(edited)
    fb, fa = feature_map(before), feature_map(after)
    out: list[FeatureImpact] = []
    for fid in affected_by_all(before, edited):
        b, a = fb[fid], fa.get(fid)
        flags: list[str] = []
        if a is None:
            flags.append("missing_after")
        else:
            if a.get("state") == "error":
                flags.append("failed")
            if a.get("state") != b.get("state"):
                flags.append("state_changed")
        changed = a is None or not _same(
            b.get("parameters"), a.get("parameters"), tol.linear_mm
        )
        out.append(
            FeatureImpact(
                id=fid,
                type=str(b.get("type", "")),
                relation="edited" if fid in edited else "downstream",
                state_before=b.get("state"),
                state_after=None if a is None else a.get("state"),
                changed=changed,
                flags=flags,
            )
        )
    return out


def _holes(inspection: Mapping[str, Any]) -> list[HoleSide]:
    holes = (inspection.get("body") or {}).get("holes") or []
    if not holes:
        holes = inspection.get("holes") or []
    return [
        HoleSide(
            diameter_mm=float(h["diameter_mm"]),
            center_mm=tuple(float(c) for c in h["center_mm"]),
        )
        for h in holes
    ]


def hole_deltas(
    before: Mapping[str, Any], after: Mapping[str, Any], tol: Tolerances
) -> list[HoleDelta]:
    """Match holes by nearest XY centre (greedy, deterministic); report resize, move, loss, new holes.

    Of bores on one axis the nearest in height is taken, and one that did not move is kept for itself (D-089).
    """
    pending, base = _holes(after), _holes(before)
    out: list[HoleDelta] = []

    def beside(b: HoleSide, a: HoleSide) -> bool:
        return math.dist(b.center_mm[:2], a.center_mm[:2]) <= tol.linear_mm

    def unmoved(b: HoleSide, a: HoleSide) -> bool:
        return math.dist(b.center_mm, a.center_mm) <= tol.linear_mm

    for k, b in enumerate(base):
        same_axis = [o for o in base[k + 1 :] if beside(b, o)]
        free = [
            i
            for i, a in enumerate(pending)
            if unmoved(b, a) or not any(unmoved(o, a) for o in same_axis)
        ]
        best = min(
            free,
            key=lambda i: (
                round(math.dist(b.center_mm[:2], pending[i].center_mm[:2]), 6),
                abs(b.center_mm[2] - pending[i].center_mm[2]),
            ),
            default=None,
        )
        if best is None:
            out.append(HoleDelta(before=b, after=None, flags=["lost"]))
            continue
        a = pending.pop(best)
        flags = []
        if abs(a.diameter_mm - b.diameter_mm) > tol.linear_mm:
            flags.append("resized")
        if math.dist(a.center_mm, b.center_mm) > tol.linear_mm:
            flags.append("moved")
        out.append(HoleDelta(before=b, after=a, flags=flags))
    out.extend(HoleDelta(before=None, after=a, flags=["new"]) for a in pending)
    return out


def geometry_delta(
    before: Mapping[str, Any], after: Mapping[str, Any], tol: Tolerances
) -> GeometryDelta:
    bb, ba = before.get("body") or {}, after.get("body") or {}
    box_b = (bb.get("bounding_box_mm") or {}).get("size")
    box_a = (ba.get("bounding_box_mm") or {}).get("size")
    changed = box_b is None or box_a is None or not _same(box_b, box_a, tol.linear_mm)
    vb, va = bb.get("volume_mm3"), ba.get("volume_mm3")
    return GeometryDelta(
        bounding_box_mm=BoxDelta(before=box_b, after=box_a, changed=bool(changed)),
        volume_mm3=Delta(
            before=vb, after=va, delta=None if vb is None or va is None else va - vb
        ),
        holes=hole_deltas(before, after, tol),
    )


def build_report(
    *,
    document: str,
    change: ChangeRecord | Sequence[ChangeRecord],
    edited_feature: str | Sequence[str],
    before: Mapping[str, Any],
    after: Mapping[str, Any] | None,
    validation: dict[str, Any] | None = None,
    warnings: list[dict[str, Any]] | None = None,
    error: dict[str, Any] | None = None,
    base_revision_id: str | None = None,
    change_request_id: str | None = None,
    tolerances: Tolerances | None = None,
    analyzers: dict[str, Analyzer] | None = None,
) -> ImpactReport:
    """Assemble the report. ``after`` is ``None`` when the dry run failed before a result existed.

    The outcome is ``failed`` when the operation errored, any affected feature ended in ``error``,
    or the validation status is ``fail``. A failed report is complete but cannot be approved.
    """
    tol = tolerances or Tolerances()
    before = dict(before)
    changes = [change] if isinstance(change, ChangeRecord) else list(change)
    edited = (edited_feature,) if isinstance(edited_feature, str) else edited_feature
    ctx = AnalysisContext(
        before, edited[0], document, base_revision_id, more_edited=tuple(edited[1:])
    )
    downstream = run_all(ctx, analyzers)
    impacts: list[FeatureImpact] = []
    geometry = None
    warnings = list(warnings or [])
    if after is not None:
        impacts = feature_impacts(before, after, edited, tol)
        geometry = geometry_delta(before, after, tol)
        lost = sum("lost" in h.flags for h in geometry.holes)
        if lost:
            warnings.append(
                {
                    "code": "HOLE_LOST",
                    "message": f"{lost} hole(s) of the base document are no longer in the result.",
                }
            )
    else:  # nothing was measured: still say what the change would have touched
        fb = feature_map(before)
        impacts = [
            FeatureImpact(
                id=fid,
                type=str(fb[fid].get("type", "")),
                relation="edited" if fid in edited else "downstream",
                state_before=fb[fid].get("state"),
                flags=["not_evaluated"],
            )
            for fid in affected_by_all(before, edited)
        ]
    outcome = "ok"
    if error is None and after is None:
        error = {
            "code": ErrorCode.EXECUTION_FAILED.value,
            "message": "The dry run produced no result.",
            "retryable": False,
            "details": {},
        }
    broke = [i.id for i in impacts if "failed" in i.flags or "missing_after" in i.flags]
    if error is None and broke:
        error = {
            "code": ErrorCode.GEOMETRY_VALIDATION_FAILED.value,
            "message": "The change breaks: " + ", ".join(broke) + ".",
            "retryable": False,
            "details": {"features": broke},
        }
    if error is not None or (validation or {}).get("status") == "fail":
        outcome = "failed"
    report = ImpactReport(
        change_request_id=change_request_id,
        document=document,
        base_revision_id=base_revision_id,
        change=changes[0],
        changes=changes,
        outcome=outcome,
        error=error,
        affected_features=impacts,
        geometry=geometry,
        validation=validation,
        warnings=warnings,
        downstream=downstream,
    )
    return report.with_hash()


def reports_agree(
    a: ImpactReport, b: ImpactReport, tolerances: Tolerances | None = None
) -> bool:
    """True when two dry runs of the same change measured the same thing (within tolerance).

    Used before applying: the approved report and a fresh run must agree, else nothing is promoted.
    Compared: outcome, affected feature ids/flags/states, bounding box, volume (relative), holes.
    """
    tol = tolerances or Tolerances()
    if a.outcome != b.outcome or a.all_changes != b.all_changes:
        return False
    sig = lambda r: [  # noqa: E731
        (i.id, i.relation, i.state_after, tuple(i.flags)) for i in r.affected_features
    ]
    if sig(a) != sig(b):
        return False
    ga, gb = a.geometry, b.geometry
    if ga is None or gb is None:
        return ga is None and gb is None
    if not _same(ga.bounding_box_mm.after, gb.bounding_box_mm.after, tol.linear_mm):
        return False
    va, vb = ga.volume_mm3.after, gb.volume_mm3.after
    if (va is None) != (vb is None) or (
        va is not None
        and abs(va - vb) > tol.volume_relative * max(abs(va), abs(vb), 1.0)
    ):
        return False
    if len(ga.holes) != len(gb.holes):
        return False
    return all(
        _same(
            x.model_dump(mode="json")["after"],
            y.model_dump(mode="json")["after"],
            tol.linear_mm,
        )
        and x.flags == y.flags
        for x, y in zip(ga.holes, gb.holes, strict=True)
    )
