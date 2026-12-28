"""Rules that propose views (F33 2d): sections, details and the hidden-line default. Never added silently.

Pure Python over a C15 inspection dict (``inspect_document`` data). Units: mm.

**Inspection fields used** (checked against ``cad_engine/runtime/freecad_runtime.py``, 2026-12-22):

* ``body.bounding_box_mm.min`` / ``.max`` (absent or null when the body holds no solid): the body extent.
* ``body.holes[]``: ``diameter_mm``, ``center_mm`` (axis point at the lower end), ``axis`` (unit),
  ``depth_mm``. Stepped bores, counterbores and countersinks are **not** returned (the runtime notes them
  only for imported geometry, F22). They are reported here as ``needs_input``.
* ``features[]`` with ``type == "pocket"``: ``parameters.type`` (``Length``, ``ThroughAll``, ...) and
  ``parameters.length_mm``. The pocket **position and profile are not returned**: ``needs_input``.
* ``features[]`` with ``type == "fillet"`` or ``"chamfer"``: ``parameters.radius_mm`` or ``size_mm``.

**Not available, so every proposal that needs it is ``needs_input`` (never guessed):** pocket position,
counterbore/countersink/step detection (Body path), the face each hole opens to.

**Through or blind** is derived from measured values: a hole is through when its axial span equals the
body's extent along its axis (within ``EXTENT_TOL_MM``). Nothing is invented: if the bounding box is
missing, the hole's through state is ``needs_input``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from engineering.drawing_engine.models import Standard, scale_label

# Which plain view looks straight down a hole's axis (index 0 = X, 1 = Y, 2 = Z), so the hole is a circle.
HOLE_VIEW_BY_AXIS: dict[int, str] = {0: "right", 1: "front", 2: "top"}

# The side each plain view looks from, as in ``body.holes[].visible_from``.
EYE_SIDE: dict[str, str] = {"top": "+z", "front": "-y", "right": "+x", "left": "-x"}

# The sheet the rules assume when the caller does not say which views it has.
DEFAULT_VIEWS = ("front", "top", "right")

_STRICT = ConfigDict(extra="forbid", allow_inf_nan=False)
EXTENT_TOL_MM = 0.01
SMALL_FEATURE_MM = (
    2.0  # projected size under this at the sheet scale gets a detail view (spec 2.5)
)
DETAIL_MIN_MM = (
    5.0  # the drawn size (model diameter x detail scale) a detail must reach
)
# Standard enlargement ratios (2:1, 5:1, 10:1). ISO 5455: each ratio is relative to the REAL PART, not to the
# parent view. A detail labelled 5:1 draws the hole at 5 x its real size, whatever the parent view's scale.
DETAIL_SCALES = (2.0, 5.0, 10.0)

ProposalKind = Literal["view", "section", "detail", "hidden_lines"]
ProposalStatus = Literal["proposed", "needs_input"]


class Proposal(BaseModel):
    """A view the app suggests. ``proposed`` is ready; ``needs_input`` names what is missing."""

    model_config = _STRICT

    kind: ProposalKind
    status: ProposalStatus
    reason: str
    feature: str | None = None
    base_view: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    missing: list[str] = Field(default_factory=list)


class ProposalSet(BaseModel):
    """All proposals for one inspection, in the order the rules produce them."""

    model_config = _STRICT

    proposals: list[Proposal] = Field(default_factory=list)

    def of(
        self, kind: ProposalKind, status: ProposalStatus | None = None
    ) -> list[Proposal]:
        return [
            p
            for p in self.proposals
            if p.kind == kind and (status is None or p.status == status)
        ]


def _vec(values: list[float]) -> tuple[float, float, float]:
    return (float(values[0]), float(values[1]), float(values[2]))


def _dot(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def axis_index(axis: tuple[float, float, float]) -> int | None:
    """The principal axis (0 = X, 1 = Y, 2 = Z) if ``axis`` is axis-aligned, else ``None``."""
    for i, comp in enumerate(axis):
        if abs(abs(comp) - 1.0) <= 1e-6:
            return i
    return None


def body_extent(
    inspection: dict[str, Any],
) -> tuple[tuple[float, float, float], tuple[float, float, float]] | None:
    box = inspection.get("body", {}).get("bounding_box_mm")
    if not box:
        return None
    return _vec(box["min"]), _vec(box["max"])


def is_through(
    hole: dict[str, Any],
    extent: tuple[tuple[float, float, float], tuple[float, float, float]],
) -> bool:
    """True when the hole's axial span equals the body's extent along its axis."""
    axis = _vec(hole["axis"])
    lo_pt, hi_pt = extent
    # Project the eight corners onto the axis to get the body's span along it.
    corners = [
        (x, y, z)
        for x in (lo_pt[0], hi_pt[0])
        for y in (lo_pt[1], hi_pt[1])
        for z in (lo_pt[2], hi_pt[2])
    ]
    values = [_dot(c, axis) for c in corners]
    body_lo, body_hi = min(values), max(values)
    lo = _dot(_vec(hole["center_mm"]), axis)
    hi = lo + float(hole["depth_mm"])
    return abs(lo - body_lo) <= EXTENT_TOL_MM and abs(hi - body_hi) <= EXTENT_TOL_MM


def _hole_id(index: int) -> str:
    return f"hole_{index}"


def hidden_from(hole: dict[str, Any], view: str) -> bool:
    """True when the part was measured and ``view`` cannot show this hole as a circle.

    ``visible_from`` is measured on the solid. An inspection without it says nothing, so nothing is hidden.
    """
    seen = hole.get("visible_from")
    return seen is not None and EYE_SIDE[view] not in seen


def section_cut(hole: dict[str, Any]) -> tuple[str, str] | None:
    """``(cut normal axis, base view)`` of a full section along ``hole``, or ``None`` when no main axis works.

    The cut plane holds the hole's axis, so its normal is a main axis perpendicular to it: Y first (the section
    then looks like a front view), else X, else Z. The base view must show the plane edge-on to carry the cut
    line: the top view does for Y and X, the front view for Z. ``add_section_view`` refuses anything else.
    """
    axis = _vec(hole["axis"])
    for name, base in (("y", "top"), ("x", "top"), ("z", "front")):
        if abs(axis["xyz".index(name)]) <= 1e-6:
            return name, base
    return None


def _section_proposal(index: int, hole: dict[str, Any], reason: str) -> Proposal:
    """A section through hole ``index``; ``needs_input`` when no main axis is perpendicular to it."""
    cut = section_cut(hole)
    if cut is None:
        return Proposal(
            kind="section",
            status="needs_input",
            reason=f"{reason}; no cut along X, Y or Z contains its axis",
            feature=_hole_id(index),
            missing=["cut_along_the_hole"],
        )
    return Proposal(
        kind="section",
        status="proposed",
        reason=reason,
        feature=_hole_id(index),
        base_view=cut[1],
        params={
            "cut": {"axis": cut[0], "feature": _hole_id(index)},
            "hole_axis_index": axis_index(_vec(hole["axis"])),
            "through_point_mm": list(hole["center_mm"]),
        },
    )


def _view_along(axis_i: int, views: Sequence[str]) -> str:
    """The view of this sheet that looks along the axis: for X its side view, left or right."""
    if axis_i == 0 and "left" in views and "right" not in views:
        return "left"
    return HOLE_VIEW_BY_AXIS[axis_i]


def view_that_shows(hole: dict[str, Any]) -> str:
    """What to add so that a hidden hole is seen: the left view when it opens to -X, else a section."""
    return "left" if EYE_SIDE["left"] in (hole.get("visible_from") or []) else "section"


def propose_views(
    inspection: dict[str, Any],
    *,
    sheet_scale: float,
    standard: Standard = "ISO",
    views: Sequence[str] = DEFAULT_VIEWS,
) -> ProposalSet:
    """Propose sections, details and the hidden-line default for one inspection (F33 2d).

    ``sheet_scale`` is the ratio on the sheet (0.5 means 1:2). ``standard`` is recorded for the caller;
    the rules do not depend on it. ``views`` are the directions on the sheet: a proposal only names one of them
    as a base view, and the hidden-line default lists exactly its front, top and side views. Raises ``ValueError`` for a non-positive scale.
    """
    if not sheet_scale > 0:
        raise ValueError("sheet_scale must be greater than 0")
    proposals: list[Proposal] = []
    holes = list(inspection.get("body", {}).get("holes", []))
    extent = body_extent(inspection)
    pockets = [
        f
        for f in inspection.get("features", [])
        if f.get("type") == "pocket" and f.get("state") == "valid"
    ]
    blind_holes: list[int] = []
    internal_features = False

    # ---- Holes: through or blind, then a section for the first blind one.
    if holes and extent is None:
        proposals.append(
            Proposal(
                kind="section",
                status="needs_input",
                reason="holes are present but the body has no bounding box, so blind and through cannot be decided",
                missing=["body.bounding_box_mm"],
            )
        )
    for index, hole in enumerate(holes):
        if extent is None:
            break
        if is_through(hole, extent):
            continue
        blind_holes.append(index)
        internal_features = True
    if blind_holes:
        first = blind_holes[0]
        hole = holes[first]
        others = [_hole_id(i) for i in blind_holes[1:]]
        reason = (
            f"blind hole diameter {hole['diameter_mm']:g} mm, depth {hole['depth_mm']:g} mm: no outer view "
            "shows its bottom"
        )
        if others:
            reason += f"; also blind: {', '.join(others)}"
        proposals.append(_section_proposal(first, hole, reason))

    # ---- Holes that the view along their axis cannot show (they open to the other side).
    for index, hole in enumerate(holes):
        axis_i = axis_index(_vec(hole["axis"]))
        if axis_i is None or not hidden_from(hole, _view_along(axis_i, views)):
            continue
        shown_in = _view_along(axis_i, views)
        hidden_reason = (
            f"{_hole_id(index)} (diameter {hole['diameter_mm']:g} mm) is hidden in the "
            f"{shown_in} view"
        )
        other_side = {"left": "right", "right": "left"}.get(shown_in)
        if other_side and EYE_SIDE[other_side] in (hole.get("visible_from") or []):
            proposals.append(
                Proposal(
                    kind="view",
                    status="proposed",
                    reason=f"{hidden_reason}; the {other_side} view shows it as a circle",
                    feature=_hole_id(index),
                    params={"direction": other_side},
                )
            )
        elif index not in blind_holes[:1]:  # the first blind hole has its section
            proposals.append(
                _section_proposal(
                    index,
                    hole,
                    f"{hidden_reason}; no available view looks from its open side, so a section "
                    "through it shows its width and depth",
                )
            )

    # ---- Counterbores, countersinks and stepped bores are not reported by the Body path (any hole present).
    if holes:
        proposals.append(
            Proposal(
                kind="section",
                status="needs_input",
                reason=(
                    "counterbores, countersinks and stepped bores are not reported for a Body; a section "
                    "for them cannot be proposed. Confirm the holes or add the feature"
                ),
                missing=["counterbore_or_countersink_detection"],
            )
        )

    # ---- Pockets: through-all needs no section; any other depth needs a position we do not have.
    for pocket in pockets:
        params = pocket.get("parameters", {})
        if params.get("type") == "ThroughAll":
            continue
        internal_features = True
        proposals.append(
            Proposal(
                kind="section",
                status="needs_input",
                reason=(
                    f"pocket {pocket.get('name') or pocket.get('id')} ({params.get('type', 'unknown')}, "
                    f"{'up to a face' if params.get('up_to') else str(params.get('length_mm')) + ' mm'}) may hide its floor; its position is not in the inspection"
                ),
                feature=pocket.get("id"),
                missing=["pocket_position"],
            )
        )

    # ---- Details: a hole whose diameter at the sheet scale is under 2 mm.
    for index, hole in enumerate(holes):
        projected = float(hole["diameter_mm"]) * sheet_scale
        if projected >= SMALL_FEATURE_MM:
            continue
        diameter = float(hole["diameter_mm"])
        # The smallest standard enlargement (relative to the real part) that is larger than the sheet view and
        # draws the hole at least DETAIL_MIN_MM wide. Drawn size = diameter x scale (no sheet scale in it).
        scale = next(
            (
                s
                for s in DETAIL_SCALES
                if s > sheet_scale and diameter * s >= DETAIL_MIN_MM
            ),
            None,
        )
        axis_i = axis_index(_vec(hole["axis"]))
        base = _view_along(axis_i, views) if axis_i is not None else None
        if scale is None or base is None:
            proposals.append(
                Proposal(
                    kind="detail",
                    status="needs_input",
                    reason=(
                        f"{_hole_id(index)} is {projected:.2f} mm at this sheet scale; no standard enlargement "
                        f"reaches {DETAIL_MIN_MM:g} mm, or its axis is not axis-aligned"
                    ),
                    feature=_hole_id(index),
                    missing=[
                        "detail_scale" if scale is None else "axis_aligned_base_view"
                    ],
                )
            )
            continue
        proposals.append(
            Proposal(
                kind="detail",
                status="proposed",
                reason=(
                    f"{_hole_id(index)} is {projected:.2f} mm at this sheet scale (under {SMALL_FEATURE_MM:g} mm); "
                    f"detail at {scale_label(scale)} (relative to the real part) draws it "
                    f"{diameter:g} x {scale:g} = {diameter * scale:.2f} mm"
                ),
                feature=_hole_id(index),
                base_view=base,
                params={
                    "anchor": _hole_id(index),
                    "scale": scale,
                    "label": scale_label(scale),
                    "drawn_mm": round(diameter * scale, 6),
                },
            )
        )

    # ---- Hidden lines: on by default for a part with an internal feature, off when a section covers it.
    section_proposed = any(
        p.kind == "section" and p.status == "proposed" for p in proposals
    )
    if internal_features:
        hidden_default = not section_proposed
        reason = (
            "internal features are shown by a section; hidden lines off by default (ISO practice)"
            if section_proposed
            else "internal features are not covered by a section; hidden lines on by default"
        )
    else:
        hidden_default = False
        reason = "no internal features found; hidden lines off by default"
    proposals.append(
        Proposal(
            kind="hidden_lines",
            status="proposed",
            reason=reason,
            params={
                "default": hidden_default,
                "views": [v for v in views if v != "isometric"],
            },
        )
    )
    return ProposalSet(proposals=proposals)


__all__ = [
    "EYE_SIDE",
    "HOLE_VIEW_BY_AXIS",
    "hidden_from",
    "view_that_shows",
    "axis_index",
    "body_extent",
    "is_through",
    "DETAIL_MIN_MM",
    "DETAIL_SCALES",
    "EXTENT_TOL_MM",
    "SMALL_FEATURE_MM",
    "Proposal",
    "ProposalSet",
    "propose_views",
    "section_cut",
]
