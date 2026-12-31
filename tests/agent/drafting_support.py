"""F39 step 1: requests and drafts written by hand for the five reference parts. No model wrote any of this.

A draft is the answer that a model should give (section B3 of ``F39_text-to-cad-v2.md``). Lengths in mm. The names used
here for keys and choices are the ones the drafting code has to know.
"""

from __future__ import annotations

import copy
import importlib
import math
from typing import Any, NamedTuple

from cad_ir import PartIR, parse_cad_ir
from cad_ir.translators.to_operations import translate_to_operations

CONVENTION = "Convention: first hole on the X axis"
KEYWAY_CONVENTION = "Convention: keyway on the negative Y axis"
ASSUMPTIONS = {"bore_in_center", "circle_all_round", "hole_goes_through"}


def drafting() -> Any:
    """Imported in the test, not at the top: each test then says for itself what is missing."""
    return importlib.import_module("agent_core.drafting")


# ---- writing a draft ---------------------------------------------------------------------
def v(name: str, number: float | None, quote: str | None, unit: str | None = "mm") -> dict[str, Any]:  # fmt: skip
    feature, key = name.split(".")
    return {"feature": feature, "key": key, "number": number, "unit": unit, "quote": quote}  # fmt: skip


def c(name: str, choice: str, quote: str | None) -> dict[str, Any]:
    feature, key = name.split(".")
    return {"feature": feature, "key": key, "choice": choice, "quote": quote}


def draft(features: str, values: list, choices: list | None = None) -> dict[str, Any]:
    """``features``: "base:disc bore:hole", in building order."""
    pairs = [f.split(":") for f in features.split()]
    return {
        "features": [{"id": i, "type": t} for i, t in pairs],
        "values": values,
        "choices": choices or [],
        "not_expressible": [],
    }


def _is(item: dict[str, Any], name: str) -> bool:
    return f"{item['feature']}.{item['key']}" == name


def without(source: dict[str, Any], *names: str) -> dict[str, Any]:
    """A copy without these values or choices. A name that is not there is a mistake in the test."""
    out = copy.deepcopy(source)
    for name in names:
        before = len(out["values"]) + len(out["choices"])
        for part in ("values", "choices"):
            out[part] = [i for i in out[part] if not _is(i, name)]
        assert len(out["values"]) + len(out["choices"]) == before - 1, name
    return out


def changed(source: dict[str, Any], name: str, **new: Any) -> dict[str, Any]:
    out = copy.deepcopy(source)
    found = [i for i in out["values"] + out["choices"] if _is(i, name)]
    assert len(found) == 1 and set(new) <= set(found[0]), name
    found[0].update(new)
    return out


def plus(source: dict[str, Any], *items: dict[str, Any], features: str = "") -> dict[str, Any]:  # fmt: skip
    out = copy.deepcopy(source)
    out["features"] += draft(features, [])["features"]
    for item in items:
        out["choices" if "choice" in item else "values"].append(item)
    return out


def swap(text: str, old: str, new: str) -> str:
    assert text.count(old) == 1, old
    return text.replace(old, new)


class Part(NamedTuple):
    request: str
    draft: dict[str, Any]


# ---- the five reference parts, everything stated ------------------------------------------
FLANGE = Part(
    "Flange 120 mm in diameter and 16 mm thick. On top in the center is a hub, 50 mm in diameter and 20 mm high. "
    "A 30 mm bore goes through the center, with a counterbore of 36 mm diameter and 5 mm depth at the top. "
    "Six tapped M8 holes on a 90 mm bolt circle, evenly spaced all the way round, go through the disc.",
    draft(
        "base:disc hub:boss bore:hole bolts:hole_circle",
        [
            v("base.diameter", 120, "120 mm in diameter"),
            v("base.height", 16, "16 mm thick"),
            v("hub.diameter", 50, "50 mm in diameter"),
            v("hub.height", 20, "20 mm high"),
            v("bore.diameter", 30, "30 mm bore"),
            v("bore.counterbore_diameter", 36, "counterbore of 36 mm diameter"),
            v("bore.counterbore_depth", 5, "5 mm depth"),
            v("bolts.count", 6, "Six tapped M8 holes", None),
            v("bolts.circle_diameter", 90, "90 mm bolt circle"),
        ],
        [
            c("hub.on", "top", "On top"),
            c("hub.position", "center", "in the center is a hub"),
            c("bore.position", "center", "through the center"),
            c("bore.extent", "through", "goes through"),
            c("bore.on", "top", "at the top"),
            c("bolts.thread", "M8", "M8"),
            c("bolts.use", "tapped", "tapped M8 holes"),
            c("bolts.spread", "all_round", "all the way round"),
            c("bolts.extent", "through", "go through the disc"),
        ],
    ),
)
SHAFT = Part(
    "Shaft with two steps. The first is 20 mm in diameter and 30 mm long, the second 30 mm in diameter and 40 mm long. "
    "In the second step is a keyway, 6 mm wide and 4 mm deep, 20 mm long between the centers of its ends. "
    "The center of its nearest end is 40 mm from the thin end of the shaft.",
    draft(
        "thin:section thick:section key:keyway",
        [
            v("thin.diameter", 20, "20 mm in diameter"),
            v("thin.length", 30, "30 mm long"),
            v("thick.diameter", 30, "30 mm in diameter"),
            v("thick.length", 40, "40 mm long"),
            v("key.width", 6, "6 mm wide"),
            v("key.depth", 4, "4 mm deep"),
            v("key.length", 20, "20 mm long between the centers"),
            v("key.end_distance", 40, "40 mm from the thin end"),
        ],
        [
            c("key.length_measured", "centers", "between the centers of its ends"),
            c("key.from_end", "first", "from the thin end"),
            c("key.distance_to", "center", "The center of its nearest end"),
        ],
    ),
)
_CORNERS = ((12, 12), (88, 12), (12, 58), (88, 58))
ENCLOSURE = Part(
    "Enclosure, outside 100 mm long, 70 mm wide and 40 mm high, open at the top, with walls 2.5 mm thick. "
    "The upright edges are rounded with a radius of 6 mm, the outline of the bottom with a radius of 1.5 mm. "
    "On the inside floor stand four bosses, each 8 mm in diameter and 25 mm high, "
    "at (12, 12), (88, 12), (12, 58) and (88, 58) mm from the outside corner. "
    "Four 3.4 mm holes go through from the underside, 12 mm from the edges.",
    draft(
        "base:block corners:fillet case:shell foot:fillet b1:boss b2:boss b3:boss b4:boss screws:corner_holes",
        [
            v("base.length", 100, "100 mm long"),
            v("base.width", 70, "70 mm wide"),
            v("base.height", 40, "40 mm high"),
            v("corners.radius", 6, "radius of 6 mm"),
            v("case.thickness", 2.5, "walls 2.5 mm thick"),
            v("foot.radius", 1.5, "radius of 1.5 mm"),
            *[
                value
                for i, (x, y) in enumerate(_CORNERS, 1)
                for value in (
                    v(f"b{i}.diameter", 8, "each 8 mm in diameter"),
                    v(f"b{i}.height", 25, "25 mm high"),
                    v(f"b{i}.x", x, f"({x}, {y})"),
                    v(f"b{i}.y", y, f"({x}, {y})"),
                )
            ],
            v("screws.count", 4, "Four 3.4 mm holes", None),
            v("screws.diameter", 3.4, "3.4 mm holes"),
            v("screws.edge_distance", 12, "12 mm from the edges"),
        ],
        [
            c("corners.edges", "upright", "upright edges"),
            c("case.open_side", "top", "open at the top"),
            c("case.sizes", "outside", "outside 100 mm long"),
            c("foot.edges", "bottom_outline", "outline of the bottom"),
            *[
                choice
                for i in (1, 2, 3, 4)
                for choice in (
                    c(f"b{i}.on", "inside_floor", "On the inside floor"),
                    c(f"b{i}.position", "from_corner", "from the outside corner"),
                    c(f"b{i}.corner", "outside", "from the outside corner"),
                )
            ],
            c("screws.on", "bottom", "from the underside"),
            c("screws.extent", "through", "go through"),
        ],
    ),
)
BRACKET = Part(
    "L-shaped bracket, 30 mm wide and 5 mm thick. Measured outside, the flat leg is 60 mm long and the upright leg "
    "is 40 mm high. A 9 mm hole goes through the flat leg, 20 mm from its end and 15 mm from the side. "
    "A 7 mm hole passes through the upright leg, 12 mm from its end and 14 mm from the side.",
    draft(
        "base:angle h1:hole h2:hole",
        [
            v("base.width", 30, "30 mm wide"),
            v("base.thickness", 5, "5 mm thick"),
            v("base.leg_flat", 60, "flat leg is 60 mm long"),
            v("base.leg_upright", 40, "upright leg is 40 mm high"),
            v("h1.diameter", 9, "9 mm hole"),
            v("h1.x", 20, "20 mm from its end"),
            v("h1.y", 15, "15 mm from the side"),
            v("h2.diameter", 7, "7 mm hole"),
            v("h2.x", 12, "12 mm from its end"),
            v("h2.y", 14, "14 mm from the side"),
        ],
        [
            c("base.legs_measured", "outside", "Measured outside"),
            c("h1.on", "flat_leg", "through the flat leg"),
            c("h1.extent", "through", "goes through"),
            c("h1.position", "from_end_and_side", "20 mm from its end and 15 mm from the side"),
            c("h2.on", "upright_leg", "through the upright leg"),
            c("h2.extent", "through", "passes through"),
            c("h2.position", "from_end_and_side", "12 mm from its end and 14 mm from the side"),
        ],
    ),
)  # fmt: skip
SPACER = Part(
    "Round spacer, 20 mm in diameter and 15 mm long, with a 10 mm hole through the center.",
    draft(
        "base:disc bore:hole",
        [
            v("base.diameter", 20, "20 mm in diameter"),
            v("base.height", 15, "15 mm long"),
            v("bore.diameter", 10, "10 mm hole"),
        ],
        [
            c("bore.position", "center", "through the center"),
            c("bore.extent", "through", "hole through"),
        ],
    ),
)
GOOD = {"flange": FLANGE, "shaft": SHAFT, "enclosure": ENCLOSURE, "bracket": BRACKET, "spacer": SPACER}  # fmt: skip

# The example of section B1. It says nothing about the three layout facts.
PLAIN_FLANGE = Part(
    "Flange 120 mm outside, 50 mm bore, 15 mm thick, six 9 mm holes on a 90 mm bolt circle.",
    draft(
        "base:disc bore:hole bolts:hole_circle",
        [
            v("base.diameter", 120, "120 mm outside"),
            v("base.height", 15, "15 mm thick"),
            v("bore.diameter", 50, "50 mm bore"),
            v("bolts.count", 6, "six 9 mm holes", None),
            v("bolts.diameter", 9, "9 mm holes"),
            v("bolts.circle_diameter", 90, "90 mm bolt circle"),
        ],
    ),
)


# ---- corner holes "N mm from the edges" (step 2) --------------------------------------------
def from_the_edges(face: str, words: str = "from the edges", *, hollow: bool = True) -> Part:  # fmt: skip
    """Four holes on ``face`` (the words of the request) of a box. 10 mm from the edges on every face."""
    on = {
        "in the inside floor": "inside_floor",
        "from the underside": "bottom",
        "from the top": "top",
    }
    go = " go" if face.startswith("from") else ""
    side = on.get(face) or face.removeprefix("through the ").removesuffix(" wall")
    walls = ", open at the top, walls 2 mm thick" if hollow else ""
    request = (
        f"Box, outside 100 mm long, 60 mm wide and 40 mm high{walls}. "
        f"Four 5 mm holes{go} {face}, 10 mm {words}."
    )
    answer = draft(
        f"base:block{' case:shell' if hollow else ''} h:corner_holes",
        [
            v("base.length", 100, "100 mm long"),
            v("base.width", 60, "60 mm wide"),
            v("base.height", 40, "40 mm high"),
            v("h.count", 4, "Four 5 mm holes", None),
            v("h.diameter", 5, "5 mm holes"),
            v("h.edge_distance", 10, f"10 mm {words}"),
        ],
        [c("h.on", side, face)],
    )
    if hollow:
        answer = plus(
            answer,
            v("case.thickness", 2, "walls 2 mm thick"),
            c("case.open_side", "top", "open at the top"),
            c("case.sizes", "outside", "outside 100 mm long"),
        )
        if "wall" in face:
            answer = plus(answer, c("h.extent", "one_wall", face))
    return Part(request, answer)


# ---- parts without a fixture: CAD-IR 0.3 written by hand ----------------------------------
def _mm(value: float) -> dict[str, Any]:
    return {"value": value, "unit": "mm"}


def _at(x: float, y: float) -> dict[str, Any]:
    return {"x": _mm(x), "y": _mm(y)}


def _ir(name: str, features: list[dict[str, Any]]) -> PartIR:
    ir = parse_cad_ir(
        {
            "schema_version": "0.3",
            "document": {"document_type": "part", "name": name, "units": "mm"},
            "coordinate_systems": [
                {"id": "cs", "origin": "part origin", "axes": "Z up", "handedness": "right"}
            ],
            "features": features,
        }
    )  # fmt: skip
    assert isinstance(ir, PartIR)
    return ir


def _hole(name: str, after: str, normal: str, x: float, y: float, diameter: float) -> dict[str, Any]:  # fmt: skip
    return {
        "id": name, "type": "hole", "depends_on": [after], "coordinate_system": "cs",
        "parameters": {
            "placement": {"on": {"normal": normal, "at": "max"}}, "positions": [_at(x, y)],
            "diameter": _mm(diameter), "through_all": True,
        },
    }  # fmt: skip


def spacer_by_hand() -> PartIR:
    return _ir(
        "spacer",
        [
            {"id": "outline", "type": "circle_sketch", "coordinate_system": "cs",
             "parameters": {"center": _at(0, 0), "radius": _mm(10)}},
            {"id": "body", "type": "extrude", "inputs": ["outline"], "depends_on": ["outline"],
             "parameters": {"length": _mm(15)}},
            _hole("bore", "body", "+Z", 0, 0, 10),
        ],
    )  # fmt: skip


def bracket_by_hand() -> PartIR:
    """The upright leg stands at X = 0, the free end of the flat leg is at X = 60."""
    corners = [(60, 0), (60, 5), (5, 5), (5, 40), (0, 40), (0, 0)]
    outline = {
        "type": "polyline", "start": _at(0, 0),
        "segments": [{"type": "line", "end": _at(*p)} for p in corners],
    }  # fmt: skip
    return _ir(
        "bracket",
        [
            {"id": "outline", "type": "sketch", "coordinate_system": "cs",
             "parameters": {"plane": "XZ", "geometry": [outline]}},
            {"id": "body", "type": "extrude", "inputs": ["outline"], "depends_on": ["outline"],
             "parameters": {"length": _mm(30), "reversed": True}},
            _hole("h1", "body", "-Z", 40, 15, 9),
            _hole("h2", "h1", "-X", 14, 28, 7),
        ],
    )  # fmt: skip


# ---- comparing two parts by what is built, not by names -----------------------------------
def _n(value: Any) -> Any:
    """Quantities to mm or degrees, rounded; everything else as it is."""
    if isinstance(value, dict) and set(value) == {"value", "unit"}:
        return round(float(value["value"]), 4) + 0.0
    if isinstance(value, dict):
        return tuple(sorted((k, _n(x)) for k, x in value.items()))
    if isinstance(value, list):
        return tuple(_n(x) for x in value)
    return round(float(value), 4) if isinstance(value, float) else value


def _xy(point: dict[str, Any]) -> tuple[float, float]:
    return _n(point["x"]), _n(point["y"])


def _outline(sketch: dict[str, Any], planes: dict[str, tuple]) -> tuple:
    plane = sketch.get("plane")
    place = planes.get(plane) or (plane, _n(sketch.get("plane_offset", _mm(0))))
    shapes = []
    for g in sketch["geometry"]:
        if g.get("construction"):
            continue
        if g["type"] == "polyline":
            points = {_xy(g["start"]), *(_xy(s["end"]) for s in g["segments"])}
            shapes.append(("polyline", tuple(sorted(points))))
        elif g["type"] == "slot":
            shapes.append(("slot", tuple(sorted((_xy(g["start"]), _xy(g["end"])))), _n(g["width"])))  # fmt: skip
        elif g["type"] == "circle":
            shapes.append(("circle", _xy(g["center"]), _n(g["radius"])))
        else:
            shapes.append((g["type"], _xy(g["origin"]), _n(g["width"]), _n(g["height"])))  # fmt: skip
    return place, tuple(shapes)


def _hole_fact(p: dict[str, Any]) -> tuple:
    entry = p.get("counterbore") or p.get("countersink")
    face = p["placement"].get("on", p["placement"])
    if p.get("through_all") and not entry and isinstance(face, dict) and "normal" in face:  # fmt: skip
        face = face["normal"][
            1
        ]  # a plain hole right through is the same from both sides
    return (
        "hole", _n(face), _n(p.get("diameter")), _n(p.get("thread")), _n(entry),
        _n(p.get("depth")), bool(p.get("through_all")), tuple(sorted(_xy(q) for q in p["positions"])),
    )  # fmt: skip


def built(ir: PartIR) -> list[tuple]:
    """What the operations make, in order. Equal bosses in a row count as one step with all their places."""
    planes: dict[str, tuple] = {}
    sketches: dict[str, tuple] = {}
    out: list[tuple] = []
    for step in translate_to_operations(ir).operations:
        p, op = step.params, step.operation
        if op == "create_datum_plane":
            planes[p["feature_id"]] = (p["plane"], _n(p["offset"]))
        elif op == "create_sketch":
            sketches[p["sketch_id"]] = _outline(p, planes)
        elif op in ("add_pad", "add_pocket", "add_revolve"):
            out.append((op, sketches[p["sketch_id"]], _n(p.get("length")), _n(p.get("angle"))))  # fmt: skip
        elif op == "add_hole":
            out.append(_hole_fact(p))
        elif op == "add_boss":
            same = ("boss", _n(p["on"]), _n(p["diameter"]), _n(p["height"]))
            places = tuple(_xy(q) for q in p["positions"])
            if out and out[-1][:4] == same:
                places += out.pop()[4]
            out.append((*same, tuple(sorted(places))))
        else:
            rest = {k: x for k, x in p.items() if k not in ("feature_id", "features")}
            if "count" in rest:
                rest["count"] = int(rest["count"])
            out.append((op, _n(rest)))
    return out


def holes_of(ir: PartIR) -> list[tuple[float, float]]:
    """(distance, angle in degrees) of the first place of every hole, from the origin."""
    found = []
    for fact in built(ir):
        if fact[0] == "hole":
            x, y = fact[-1][0]
            found.append((math.hypot(x, y), math.degrees(math.atan2(y, x))))
    return found


# ---- running the checks --------------------------------------------------------------------
def check(request: str, answer: dict[str, Any]) -> Any:
    d = drafting()
    return d.check_draft(d.PartDraft.model_validate(answer), request)


def asked(result: Any) -> set[str]:
    return {q.field for q in result.questions}


def reasons(result: Any, field: str) -> set[str]:
    return {q.reason for q in result.questions if q.field == field}


def assumed(result: Any) -> set[str]:
    return {fact.id for fact in result.assumed}
