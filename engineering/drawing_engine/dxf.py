"""DXF (R12 ASCII) writer and reader for the drawing check (F33 stage a3, ADR D-048). Pure Python.

Two producers use this module's reader: the FreeCAD runtime (TechDraw's own writer, read back by the app)
and the mock adapter (``render_dxf``, a simple writer of the same model, so the mock can run the same
check). Units: mm, Y up, as DXF has it.

The reader is only strong enough to check what was written: entity counts, the text of TEXT and MTEXT
entities, and the text and measurement (group 42) of DIMENSION entities. It is not a general DXF parser.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from engineering.drawing_engine.models import DrawingModel
from engineering.drawing_engine.primitives import (
    Primitives,
    build_primitives,
    center_mark_group,
)

_CONTROL = {"SECTION", "ENDSEC", "EOF", "TABLE", "ENDTAB"}
TEXT_HEIGHT_MM = 3.5


@dataclass
class DxfFacts:
    """What the reader found. ``numbers`` are the values a dimension can be checked against."""

    entity_counts: dict[str, int] = field(default_factory=dict)
    texts: list[str] = field(default_factory=list)
    numbers: list[float] = field(default_factory=list)

    @property
    def entities(self) -> int:
        return sum(self.entity_counts.values())


def _f(v: float) -> str:
    return f"{v:.4f}".rstrip("0").rstrip(".") or "0"


def _pairs(text: str) -> list[tuple[int, str]]:
    lines = text.splitlines()
    out: list[tuple[int, str]] = []
    for i in range(0, len(lines) - 1, 2):
        try:
            out.append((int(lines[i].strip()), lines[i + 1].strip()))
        except ValueError:
            raise ValueError(
                f"DXF group code is not a number at line {i + 1}"
            ) from None
    return out


def _line(layer: str, x1: float, y1: float, x2: float, y2: float) -> list[str]:
    return [
        "0",
        "LINE",
        "8",
        layer,
        "10",
        _f(x1),
        "20",
        _f(y1),
        "11",
        _f(x2),
        "21",
        _f(y2),
    ]


def _text(layer: str, x: float, y: float, text: str) -> list[str]:
    # DXF writes the diameter sign as %%C (AutoCAD convention); the reader keeps the text as written.
    dxf_text = text.replace("Ø", "%%C")
    return [
        "0",
        "TEXT",
        "8",
        layer,
        "10",
        _f(x),
        "20",
        _f(y),
        "40",
        _f(TEXT_HEIGHT_MM),
        "1",
        dxf_text,
    ]


def _entities(prim: Primitives, skip: set[str]) -> list[str]:
    out: list[str] = []
    for ln in prim.lines:
        if ln.group in skip:
            continue
        pts = ln.points
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            out += _line(ln.group, x1, y1, x2, y2)
    for t in prim.texts:
        if t.group not in skip:
            text = t.text
            if t.group.startswith("dim_"):  # as the runtime writes a callout (D-056)
                text = text.replace("×", "\\U+00D7")
            out += _text(t.group, t.x, t.y, text)
    return out


_CODE = re.compile(r"\\U\+([0-9A-Fa-f]{4})")


def plain_text(text: str) -> str:
    """A DXF text without its codes: ``4\\U+00D7 %%c8`` is ``4× Ø8``."""
    text = _CODE.sub(lambda m: chr(int(m.group(1), 16)), text)
    return text.replace("%%C", "Ø").replace("%%c", "Ø")


def render_dxf(model: DrawingModel) -> bytes:
    """The sheet as DXF R12 ASCII: LINE for every drawn segment, TEXT for every text. No title block frame.

    Hole position dimensions are left out, as TechDraw's headless writer leaves them out (D-048 addendum 1).
    """
    skip = {f"dim_{d.id}" for d in model.dimensions if d.kind == "position"}
    skip |= {
        center_mark_group(v.id, m.hole_index)
        for v in model.views
        for m in v.center_marks
    }
    body = [
        "0",
        "SECTION",
        "2",
        "HEADER",
        "0",
        "ENDSEC",
        "0",
        "SECTION",
        "2",
        "ENTITIES",
    ]
    body += _entities(build_primitives(model), skip)
    body += ["0", "ENDSEC", "0", "EOF"]
    return ("\n".join(body) + "\n").encode("ascii", errors="replace")


def read_dxf(data: bytes) -> DxfFacts:
    """Entity counts, texts and numbers of a DXF file (ASCII). Raises ``ValueError`` on a malformed file."""
    if not data.strip():
        raise ValueError("empty DXF")
    pairs = _pairs(data.decode("utf-8", errors="replace"))
    facts = DxfFacts()
    in_entities = False
    current: str | None = None
    entity_codes: list[tuple[int, str]] = []
    for code, value in pairs + [(0, "EOF")]:
        if code == 0:
            if current is not None and current not in _CONTROL:
                _finish(facts, current, entity_codes)
            if value == "SECTION":
                in_entities = False
            current = value
            entity_codes = []
            if value == "EOF":
                break
            continue
        if current == "SECTION" and code == 2:
            in_entities = value == "ENTITIES"
            continue
        if in_entities and current not in _CONTROL:
            entity_codes.append((code, value))
    return facts


def _finish(facts: DxfFacts, name: str, codes: list[tuple[int, str]]) -> None:
    facts.entity_counts[name] = facts.entity_counts.get(name, 0) + 1
    if name in ("TEXT", "MTEXT"):
        for code, value in codes:
            if code == 1 and value:
                facts.texts.append(value)
    if name == "DIMENSION":
        for code, value in codes:
            if code == 1 and value and value != "<>":
                facts.texts.append(value)
            if code == 42:
                facts.numbers.append(float(value))
