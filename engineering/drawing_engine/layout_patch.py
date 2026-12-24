"""LayoutPatch: a person's change to a finished drawing, applied to its ``DrawingSpec`` (F33 Step 4 part 6, C22).

Pure Python. Nothing here draws or saves: the result is a new ``DrawingSpec`` that is built like any other.

What the patch does not name stays where it was drawn. So the result carries the drawn scale and the drawn center
of every view, also when the old spec said ``auto``. A new scale places the views again that the app placed; a view
a person placed stays where it is. Nothing is clamped: a position that does not fit is refused by the layout rules.
Units: sheet mm from the lower-left corner; ``scale`` is a ratio (0.5 means 1:2).
"""

from __future__ import annotations

import math
from collections.abc import Collection, Mapping
from typing import Annotated, Any

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    ValidationError,
    field_validator,
)

from common.errors import CADError, ErrorCode
from engineering.drawing_engine.models import STANDARD_SCALES, scale_label
from engineering.drawing_engine.refusals import upper_first, view_name, view_names
from engineering.drawing_engine.spec import DrawingSpec, ViewSpec
from engineering.drawing_engine.titleblock import (
    MAX_FIELD_LENGTH,
    MAX_NOTE_LENGTH,
    MAX_NOTES,
)

MAX_VIEWS = 12
_ViewId = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")]
_Point = tuple[float, float]


class LayoutPatch(BaseModel):
    """The change. Every part but ``base_revision_id`` may be left out."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    base_revision_id: str = Field(
        min_length=1,
        max_length=48,
        description="The drawing revision this change was made on. It must still be the current one.",
    )
    positions: dict[_ViewId, _Point | None] = Field(
        default_factory=dict,
        max_length=MAX_VIEWS,
        description="View id to its new center on the sheet, mm; `null` lets the app place it.",
    )
    scale: float | None = Field(
        default=None,
        description="A standard scale as a ratio (0.5 is 1:2). The app places its views again; views placed by hand stay.",
    )
    visible: dict[_ViewId, StrictBool] = Field(
        default_factory=dict,
        max_length=MAX_VIEWS,
        description="View id to shown or hidden. A hidden view can be shown again.",
    )
    title_block: dict[
        Annotated[str, Field(max_length=64)],
        Annotated[str, Field(max_length=MAX_FIELD_LENGTH)],
    ] = Field(
        default_factory=dict,
        max_length=20,
        description="Only the fields to change; an empty text clears an optional field.",
    )
    notes: list[Annotated[str, Field(max_length=MAX_NOTE_LENGTH)]] | None = Field(
        default=None,
        max_length=MAX_NOTES,
        description="All notes of the sheet; leave out to keep them.",
    )

    @field_validator("scale")
    @classmethod
    def _standard_scale(cls, value: float | None) -> float | None:
        if value is None:
            return None
        for scale in STANDARD_SCALES:
            if math.isclose(value, scale, rel_tol=1e-9):
                return scale
        raise ValueError(
            "scale must be one of " + ", ".join(scale_label(s) for s in STANDARD_SCALES)
        )


def _bad(message: str, reason: str, **details: Any) -> CADError:
    return CADError(
        ErrorCode.INVALID_PARAMETERS, message, details={"reason": reason, **details}
    )


def _views(
    spec: DrawingSpec, visible: Mapping[str, bool], known: Mapping[str, ViewSpec]
) -> list[ViewSpec]:
    """The views left after hiding and showing. A shown view keeps the definition it had."""
    views = {v.id: v for v in spec.views}
    for view_id, show in visible.items():
        if view_id not in views and view_id not in known:
            raise _bad(
                f"The drawing never had a view {view_id!r}.",
                "unknown_view",
                view=view_id,
            )
        if not show:
            views.pop(view_id, None)
        elif view_id not in views:
            views[view_id] = known[view_id]
    if not views:
        raise _bad("At least one view must stay visible.", "no_visible_view")
    for v in views.values():
        if v.base_view is not None and v.base_view not in views:
            base = known.get(v.base_view) or next(
                b for b in spec.views if b.id == v.base_view
            )
            raise _bad(
                f"{upper_first(view_name(v))} is taken from {view_name(base)}, which is hidden. Show or hide both.",
                "base_view_hidden",
                view=v.id,
            )
    return list(views.values())


def apply_patch(
    spec: DrawingSpec,
    patch: LayoutPatch,
    *,
    drawn_scale: float,
    drawn_centers: Mapping[str, _Point],
    known_views: Mapping[str, ViewSpec],
    placed_views: Collection[str] = (),
) -> DrawingSpec:
    """``spec`` with ``patch`` applied. Raises ``CADError`` (``INVALID_PARAMETERS``) with a reason.

    ``drawn_scale`` and ``drawn_centers`` are what the base revision shows. ``known_views`` are the views this
    drawing had in any revision, for a hidden one that is shown again. ``placed_views`` are the ones whose position a
    person chose: they keep it at a new scale.
    """
    data = spec.model_dump(mode="json")
    was = DrawingSpec.model_validate(
        {**data, "scale": drawn_scale, "layout": dict(drawn_centers)}
    )
    views = _views(spec, patch.visible, known_views)
    ids = {v.id for v in views}
    rescaled = patch.scale is not None and not math.isclose(patch.scale, drawn_scale)
    layout = {
        i: tuple(c)
        for i, c in drawn_centers.items()
        if i in ids and (not rescaled or i in placed_views)
    }
    for view_id, center in patch.positions.items():
        if view_id not in ids:
            raise _bad(
                f"{upper_first(view_names([view_id], [*spec.views, *known_views.values()]))} is not on the sheet, "
                "so it cannot be moved.",
                "unknown_view",
                view=view_id,
            )
        if center is None:
            layout.pop(view_id, None)
        else:
            layout[view_id] = center
    title = {**spec.title_block, **patch.title_block}
    try:
        new = DrawingSpec.model_validate(
            {
                **data,
                "scale": patch.scale if rescaled else drawn_scale,
                "views": [v.model_dump(mode="json") for v in views],
                "layout": layout,
                "title_block": {k: v for k, v in title.items() if v.strip()},
                "notes": spec.notes if patch.notes is None else patch.notes,
            }
        )
    except ValidationError as exc:
        message = str(exc.errors()[0]["msg"]).removeprefix("Value error, ")
        raise _bad(f"The change is not valid: {message}", "bad_layout") from None
    if new.spec_hash == was.spec_hash:
        raise _bad("The change leaves the drawing as it is.", "no_change")
    return new


__all__ = ["LayoutPatch", "apply_patch"]
