"""SVG writer for a ``DrawingModel`` (F24, ADR D-035). Dependency free; units are mm.

The file is the drawing as the app understands it, not TechDraw's own export (TechDrawGui does not
load headless). Each view and dimension is a ``<g id=...>``; a dimension group carries
``data-value-mm`` so a reader can compare it with the model without parsing the text.
"""

from __future__ import annotations

from xml.sax.saxutils import escape, quoteattr

from engineering.drawing_engine.models import DrawingModel
from engineering.drawing_engine.primitives import Primitives, build_primitives


def _fmt(v: float) -> str:
    return f"{v:.3f}".rstrip("0").rstrip(".") or "0"


def render_svg(model: DrawingModel) -> str:
    """The sheet as an SVG document (``width``/``height`` in mm, Y flipped to SVG's down axis)."""
    prim: Primitives = build_primitives(model)
    h = prim.height_mm
    values = {f"dim_{d.id}": d.value_mm for d in model.dimensions}
    groups: dict[str, list[str]] = {}
    for ln in prim.lines:
        pts = " ".join(f"{_fmt(x)},{_fmt(h - y)}" for x, y in ln.points)
        dash = (
            f' stroke-dasharray="{" ".join(_fmt(d) for d in ln.dash)}"'
            if ln.dash
            else ""
        )
        groups.setdefault(ln.group, []).append(
            f'<polyline points="{pts}" fill="none" stroke="#000" stroke-width="{_fmt(ln.width_mm)}" '
            f'stroke-linecap="round" stroke-linejoin="round"{dash}/>'
        )
    for t in prim.texts:
        anchor = {"start": "start", "middle": "middle", "end": "end"}[t.anchor]
        groups.setdefault(t.group, []).append(
            f'<text x="{_fmt(t.x)}" y="{_fmt(h - t.y)}" font-size="{_fmt(t.size_mm)}" '
            f'font-family="Helvetica, Arial, sans-serif" text-anchor="{anchor}">{escape(t.text)}</text>'
        )
    body = []
    for gid, items in groups.items():
        extra = (
            f" data-value-mm={quoteattr(_fmt(values[gid]))}" if gid in values else ""
        )
        body.append(
            f"<g id={quoteattr(gid)}{extra}>\n  " + "\n  ".join(items) + "\n</g>"
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{_fmt(prim.width_mm)}mm" height="{_fmt(h)}mm" '
        f'viewBox="0 0 {_fmt(prim.width_mm)} {_fmt(h)}">\n'
        f"<title>{escape(model.title)}</title>\n"
        '<rect width="100%" height="100%" fill="#fff"/>\n'
        + "\n".join(body)
        + "\n</svg>\n"
    )
