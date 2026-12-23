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
    plan_grouped_dimensions,
    plan_like,
    x_levels,
)
from engineering.drawing_engine.dxf import read_dxf, render_dxf
from engineering.drawing_engine.svg import render_svg
from engineering.drawing_engine.titleblock import build_title_block, unfilled_fields
from engineering.drawing_engine.verify import (
    DetailTarget,
    center_mark_checks,
    detail_checks,
    detail_target,
    drawing_checks,
    dxf_center_mark_omissions,
    dxf_center_mark_warning,
    dxf_title_block_warning,
    callout_checks,
    hidden_hole_checks,
    label_checks,
    hole_skip_warning,
    hole_skips,
    sheet_checks,
    vector_checks,
    dxf_checks,
    dxf_omission_warning,
    dxf_omissions,
    export_checks,
    section_checks,
    view_report,
    overall_status,
)

__all__ = [
    "SHEET_SIZES_MM",
    "STANDARD_SCALES",
    "DetailTarget",
    "DimensionModel",
    "DimensionPlan",
    "DrawingModel",
    "PlannedDimension",
    "SkippedItem",
    "ViewModel",
    "auto_scale",
    "build_title_block",
    "center_mark_checks",
    "detail_checks",
    "detail_target",
    "drawing_checks",
    "dxf_center_mark_omissions",
    "dxf_center_mark_warning",
    "dxf_title_block_warning",
    "callout_checks",
    "hidden_hole_checks",
    "label_checks",
    "hole_skip_warning",
    "hole_skips",
    "dxf_checks",
    "sheet_checks",
    "unfilled_fields",
    "vector_checks",
    "dxf_omission_warning",
    "dxf_omissions",
    "export_checks",
    "section_checks",
    "view_report",
    "layout_views",
    "overall_status",
    "plan_dimensions",
    "plan_grouped_dimensions",
    "plan_like",
    "x_levels",
    "read_dxf",
    "read_pdf",
    "render_dxf",
    "render_pdf",
    "render_svg",
    "scale_label",
]
