"""CAD-to-drawing (F24, ADR D-035). Pure: no CAD library, no database, no FreeCAD process.

* ``models``: ``DrawingModel`` (views, dimensions, skipped items), sheet sizes, standard scales.
* ``plan``: dimensions chosen from a C15 inspection, view layout, automatic scale.
* ``verify``: independent C14 checks of a drawing and of its exported file.
* ``svg`` and ``pdf``: dependency-free writers (and a PDF re-reader) of the same model.
"""

from engineering.drawing_engine.models import (
    SHEET_SIZES_MM,
    STANDARD_SCALES,
    DimensionModel,
    DrawingModel,
    SkippedItem,
    ViewModel,
    scale_label,
)
from engineering.drawing_engine.pdf import read_pdf, render_pdf
from engineering.drawing_engine.plan import (
    DimensionPlan,
    PlannedDimension,
    auto_scale,
    layout_views,
    plan_dimensions,
    x_levels,
)
from engineering.drawing_engine.svg import render_svg
from engineering.drawing_engine.verify import (
    drawing_checks,
    export_checks,
    overall_status,
)

__all__ = [
    "SHEET_SIZES_MM",
    "STANDARD_SCALES",
    "DimensionModel",
    "DimensionPlan",
    "DrawingModel",
    "PlannedDimension",
    "SkippedItem",
    "ViewModel",
    "auto_scale",
    "drawing_checks",
    "export_checks",
    "layout_views",
    "overall_status",
    "plan_dimensions",
    "x_levels",
    "read_pdf",
    "render_pdf",
    "render_svg",
    "scale_label",
]
