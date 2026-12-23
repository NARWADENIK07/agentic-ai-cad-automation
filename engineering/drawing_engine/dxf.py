"""DXF (R12 ASCII) writer and reader for the drawing check (F33 stage a3, ADR D-048). Pure Python.

Two producers use this module's reader: the FreeCAD runtime (TechDraw's own writer, read back by the app)
and the mock adapter (``render_dxf``, a simple writer of the same model, so the mock can run the same
check). Units: mm, Y up, as DXF has it.

With layout rules 3 the app also moves the texts of TechDraw's file to their places on the sheet (``place_texts``,
D-061). Values, lines and entities stay as TechDraw wrote them.

The reader is only strong enough to check what was written: entity counts, the text of TEXT and MTEXT
entities, and the text and measurement (group 42) of DIMENSION entities. It is not a general DXF parser.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field

from engineering.drawing_engine.models import DrawingModel
from engineering.drawing_engine.primitives import (
    Primitives,
    build_primitives,
    center_mark_group,
    dxf_places,
)

_CONTROL = {"SECTION", "ENDSEC", "EOF", "TABLE", "ENDTAB"}
TEXT_HEIGHT_MM = 3.5
CAPITAL = 0.72  # height of a capital, of the font size (Helvetica). A DXF text height is that of a capital.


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


@dataclass(frozen=True)
class TextPlace:
    """One text of the DXF, sheet mm: a point of its baseline (middle, or start for a note) and capital height."""

    x: float
    y: float
    height: float


def text_places(model: DrawingModel) -> dict[str, TextPlace]:
    """Layer of the DXF -> where the sheet has that text: ``dim_<id>`` and ``note_<number>``."""
    centers = {v.id: v.center_mm for v in model.views}
    out, found = build_primitives(model), dxf_places(model)
    sizes = {t.group: t.size_mm for t in out.texts}
    places = {}
    for d in model.dimensions:
        if place := found.get(d.id):
            (cx, cy), (x, y) = centers[d.view], place["text"]
            layer = f"dim_{d.id}"
            places[layer] = TextPlace(cx + x, cy + y, sizes[layer] * CAPITAL)
    notes = [t for t in out.texts if t.group == "notes"][1:]  # the first is the heading
    for number, t in enumerate(notes, start=1):
        places[f"note_{number}"] = TextPlace(t.x, t.y, t.size_mm * CAPITAL)
    return places


def _groups(lines: list[bytes]) -> Iterator[tuple[str, str, dict[int, int]]]:
    """``(section, kind, {group code: line of its first value})`` of every entity, in file order."""
    section, kind, codes = "", "", {}
    for i in range(0, len(lines) - 1, 2):
        code, value = int(lines[i]), lines[i + 1].strip().decode("latin-1")
        if code == 0:
            yield section, kind, codes
            kind, codes = value, {}
            section = "" if value == "ENDSEC" else section
        else:
            codes.setdefault(code, i + 1)
            if kind == "SECTION" and code == 2:
                section = value
    yield section, kind, codes


def place_texts(data: bytes, model: DrawingModel) -> bytes:
    """TechDraw's DXF with every dimension text and note where the sheet has it, and as large as there (D-061).

    Only coordinates, text heights and alignments change. TechDraw writes the visible text of a dimension into a
    block, on its dimension line, and a second point into the DIMENSION, which a CAD program uses when it draws the
    dimension again; both are set, with the flag for a text placed by hand.
    """
    places = text_places(model)
    lines = data.splitlines(keepends=True)

    def put(codes: dict[int, int], values: dict[int, float | int]) -> None:
        for code, value in values.items():
            if code in codes:
                old = lines[codes[code]]
                end = old[len(old.rstrip(b"\r\n")) :]
                text = str(value) if isinstance(value, int) else _f(value)
                lines[codes[code]] = text.encode("ascii") + end

    for section, kind, codes in list(_groups(lines)):
        layer = lines[codes[8]].strip().decode("latin-1") if 8 in codes else ""
        place = places.get(layer)
        if place is None or kind not in ("TEXT", "DIMENSION"):
            continue
        x, y = place.x, place.y
        if kind == "DIMENSION":
            flags = int(lines[codes[70]]) | 128
            put(codes, {11: x, 21: y + place.height / 2, 70: flags})
            continue
        put(codes, {10: x, 20: y, 11: x, 21: y, 40: place.height})
        if layer.startswith("note_"):
            put(codes, {72: 0})
    return b"".join(lines)


@dataclass(frozen=True)
class DrawnText:
    """A text as the file shows it. ``x`` is the middle or the start of the baseline, as ``anchor`` says."""

    layer: str
    text: str
    x: float
    y: float
    height: float
    anchor: str


def read_texts(data: bytes) -> tuple[list[DrawnText], dict[str, tuple[float, float]]]:
    """Every visible text of a TechDraw DXF, and layer -> a point of the dimension line of each DIMENSION."""
    lines = data.splitlines()
    texts, points = [], {}
    for section, kind, codes in _groups(lines):
        value = {
            c: lines[i].strip().decode("utf-8", "replace") for c, i in codes.items()
        }
        if kind == "TEXT" and section in ("BLOCKS", "ENTITIES"):
            middle = int(value.get(72, "0")) == 1
            x, y = (11, 21) if middle else (10, 20)
            texts.append(
                DrawnText(
                    value.get(8, ""),
                    plain_text(value.get(1, "")),
                    float(value[x]),
                    float(value[y]),
                    float(value[40]),
                    "middle" if middle else "start",
                )
            )
        elif kind == "DIMENSION" and section == "ENTITIES":
            points[value.get(8, "")] = (float(value[10]), float(value[20]))
    return texts, points
