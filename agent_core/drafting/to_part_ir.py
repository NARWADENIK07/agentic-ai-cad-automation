"""The checked draft as a part in CAD-IR 0.3 (section B4). A pure function, no model.

Where each number comes from is set here: ``user`` for a number of the request or an answer, ``derived`` for a
calculated one, ``default`` only for the assumed full bolt circle. An unknown value stays null and blocks its feature.
"""

from __future__ import annotations

import math
from typing import Any

from agent_core.drafting.check import DraftCheck, apply_answers
from agent_core.drafting.geometry import KEYWAY_ANGLE
from agent_core.drafting.vocabulary import HOLES, LABELS, VALUES, name_of
from cad_ir import PartIR, parse_cad_ir
from common.errors import CADError, ErrorCode

_FRAME = "part"
_ZERO = {"value": 0, "unit": "mm"}
_NORMAL = {"top": "+Z", "bottom": "-Z", "front": "-Y", "back": "+Y", "left": "-X", "right": "+X", "inside_floor": "+Z"}  # fmt: skip
_EPS = 1e-6


def to_part_ir(check: DraftCheck, answers: dict[str, str], *, name: str) -> PartIR:
    """The part, with ``answers`` (field: text) filled in.

    Raises:
        CADError: ``CAPABILITY_UNSUPPORTED`` for a refused request, ``PLAN_INVALID`` for a draft with problems,
            ``CLARIFICATION_REQUIRED`` when a question is open and no null value of the part shows it.
    """
    check = apply_answers(check, answers)
    if check.refused:
        raise CADError(ErrorCode.CAPABILITY_UNSUPPORTED, "This part cannot be built.", details={"words": check.refused})  # fmt: skip
    if check.problems:
        raise CADError(ErrorCode.PLAN_INVALID, "The draft of the part is not valid.", details={"checks": [p.check for p in check.problems]})  # fmt: skip
    writer = _Writer(check)
    for feature in writer.order():
        writer.add(feature)
    ir = writer.document(name)
    if check.questions and not any(f.blocked_by for f in ir.features):
        raise _open([q.field for q in check.questions])
    return ir


def _label(type_: str, key: str, name: str, total: int) -> str:
    """The name of a value. The size of the holes and the size of their circle must not look alike."""
    if type_ in ("hole_circle", "corner_holes") and key in (
        "diameter",
        "radius",
        "depth",
    ):
        return f"{key} of each hole of {name}"
    if key in ("circle_diameter", "circle_radius") and total == 1:
        return LABELS[key]
    if key in ("circle_diameter", "circle_radius", "count"):
        return f"{LABELS[key]} of {name}"
    return f"{key.replace('_', ' ')} of {name}"


def _open(fields: list[str]) -> CADError:
    return CADError(ErrorCode.CLARIFICATION_REQUIRED, "A question is not answered yet.", details={"missing": fields})  # fmt: skip


class _Writer:
    def __init__(self, check: DraftCheck) -> None:
        self.check, self.part = check, check.layout
        self.parameters: dict[str, dict[str, Any]] = {}
        self.features: list[dict[str, Any]] = []
        self.quotes: dict[str, str] = {}
        self.last: str | None = None
        self.up: set[float] = set()  # Z of the faces that look up
        self.down: set[float] = set()
        kinds = list(check.types.items())
        # Own ids: an id of the model could be the name of a sketch that the CAD process adds.
        self.ids = {f: f"{t}_{i}" for i, (f, t) in enumerate(kinds, 1)}

    # ---- parameters
    def given(self, f: str, key: str) -> dict[str, str]:
        """A value of the person, null while it is unknown."""
        id_ = f"{self.ids[f]}_{key}"
        if id_ not in self.parameters:
            value = self.check.values.get(f"{f}.{key}")
            kind = VALUES[self.check.types[f]][key]
            unit = {"length": "mm", "angle": "deg", "count": "count"}[kind]
            self._put(id_, f, key, value.value if value else None, unit, "user")
            if value and value.quote:
                self.quotes[id_] = value.quote
        return {"ref": id_}

    def _put(self, id_: str, f: str, key: str, value: float | None, unit: str, source: str) -> dict[str, str]:  # fmt: skip
        types = self.check.types
        same = [x for x, t in types.items() if t == types[f]]
        text = _label(
            types[f], key, name_of(types[f], same.index(f) + 1, len(same)), len(same)
        )
        self.parameters[id_] = {
            "id": id_, "name": text[0].upper() + text[1:], "value": value, "unit": unit, "source": source,
            "confirmed": value is not None and source != "default", "critical": source == "user",
        }  # fmt: skip
        return {"ref": id_}

    def derived(self, f: str, key: str, value: float | None, unit: str = "mm") -> dict[str, str]:  # fmt: skip
        return self._put(f"{self.ids[f]}_{key}", f, key, value, unit, "derived")

    def point(self, f: str, key: str, p: tuple[float, float] | None) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for i, axis in enumerate("xy"):
            value = None if p is None else round(p[i], 9)
            out[axis] = dict(_ZERO) if value == 0 else self.derived(f, f"{key}_{axis}", value)  # fmt: skip
        return out

    def radius(self, f: str, key: str = "") -> dict[str, str]:
        """The radius as it is stated, or calculated from the diameter."""
        if f"{f}.{key}radius" in self.check.values:
            return self.given(f, f"{key}radius")
        self.given(f, f"{key}diameter")
        d = self.part.get(f, f"{key}diameter")
        return self.derived(f, f"{key}radius", None if d is None else d / 2)

    def diameter(self, f: str) -> dict[str, str]:
        if f"{f}.radius" not in self.check.values:
            return self.given(f, "diameter")
        self.given(f, "radius")
        return self.derived(f, "diameter", self.part.diameter(f))

    # ---- features
    def order(self) -> list[str]:
        """As in the draft; only a hollow part is hollowed out right after its upright edges are rounded."""
        types = self.check.types
        if self.part.shell is None:
            return list(types)

        def rank(f: str) -> int:
            if f == self.part.base:
                return 0
            if types[f] == "shell":
                return 2
            return 1 if self.part.choice(f, "edges") == "upright" else 3

        return sorted(types, key=rank)

    def feature(self, id_: str, type_: str, parameters: dict[str, Any], *, after: list[str] | None = None,
                sketch: str | None = None, solid: bool = True) -> str:  # fmt: skip
        depends = [*([sketch] if sketch else []), *(after or [])]
        if solid and self.last:
            depends.append(self.last)
        item = {"id": id_, "type": type_, "inputs": [sketch] if sketch else [], "depends_on": depends,
                "parameters": parameters, "coordinate_system": _FRAME}  # fmt: skip
        self.features.append(item)
        if solid:
            self.last = id_
        return id_

    def add(self, f: str) -> None:
        kind = self.check.types[f]
        if kind == "section":
            if f == self.part.base:
                self._turned()
        elif kind in HOLES:
            self._hole(f)
        else:
            getattr(self, f"_{kind}")(f)

    def _block(self, f: str) -> None:
        id_ = self.ids[f]
        sketch = self.feature(f"{id_}_sketch", "rectangle_sketch", {
            "origin": {"x": dict(_ZERO), "y": dict(_ZERO)}, "width": self.given(f, "length"),
            "height": self.given(f, "width"),
        }, solid=False)  # fmt: skip
        self.feature(id_, "extrude", {"length": self.given(f, "height")}, sketch=sketch)
        self._levels(self.part.get(f, "height"))

    def _disc(self, f: str) -> None:
        id_ = self.ids[f]
        sketch = self.feature(f"{id_}_sketch", "circle_sketch", {
            "center": {"x": dict(_ZERO), "y": dict(_ZERO)}, "radius": self.radius(f),
        }, solid=False)  # fmt: skip
        self.feature(id_, "extrude", {"length": self.given(f, "height")}, sketch=sketch)
        self._levels(self.part.get(f, "height"))

    def _levels(self, height: float | None) -> None:
        self.down.add(0.0)
        if height is not None:
            self.up.add(height)

    def _turned(self) -> None:
        """Half of the outline on the XZ plane, turned about Z. Steps of one size make one line."""
        f = self.part.base
        steps = self.part.of("section")
        radii = [self.radius(s) for s in steps]
        lengths = [self.given(s, "length") for s in steps]
        flat = self.part.sections()
        geometry, constraints = None, None
        if flat:
            points: list[tuple[float, float]] = [(0.0, 0.0), (flat[0][1], 0.0)]
            rules: list[dict[str, Any]] = [
                {"type": "fix", "a": _edge(0, "start")}, _distance(radii[0], _edge(0)),
            ]  # fmt: skip
            for i, (_, r, _, high) in enumerate(flat):
                if i and abs(r - flat[i - 1][1]) > _EPS:
                    points.append((r, flat[i][2]))
                    (self.down if r > flat[i - 1][1] else self.up).add(flat[i][2])
                    rules.append(_distance(radii[i], _edge(0, "start"), _edge(len(points) - 2, "end")) | {"axis": "x"})  # fmt: skip
                points.append((r, high))
                rules.append(_distance(lengths[i], _edge(len(points) - 2)))
            points.append((0.0, flat[-1][3]))
            geometry = [_polyline(points)]
            constraints = [*_square(points), *rules]
            self.up.add(flat[-1][3])
            self.down.add(0.0)
        sketch = self.feature(f"{self.ids[f]}_sketch", "sketch", {
            "plane": "XZ", "geometry": geometry, **({"constraints": constraints} if constraints else {}),
        }, solid=False)  # fmt: skip
        turn = self.derived(f, "full_turn", 360.0, "deg")
        self.feature(self.ids[f], "revolve", {"axis": "sketch_y", "angle": turn}, sketch=sketch)  # fmt: skip

    def _angle(self, f: str) -> None:
        """The upright leg stands at X = 0; the free end of the flat leg is at the largest X."""
        a, b, t, w = (self.given(f, k) for k in ("leg_flat", "leg_upright", "thickness", "width"))  # fmt: skip
        legs = self.part.legs()
        geometry, constraints = None, None
        if legs:
            long, high, thick, _ = legs
            if self.part.choice(f, "legs_measured") == "inside":
                a, b = self.derived(f, "leg_flat_outside", long), self.derived(f, "leg_upright_outside", high)  # fmt: skip
            points = [(0.0, 0.0), (long, 0.0), (long, thick), (thick, thick), (thick, high), (0.0, high)]  # fmt: skip
            geometry = [_polyline(points)]
            constraints = [
                {"type": "fix", "a": _edge(0, "start")}, *_square(points), _distance(a, _edge(0)), _distance(t, _edge(1)),
                _distance(b, _edge(5)), {"type": "equal", "a": _edge(1), "b": _edge(4)},
            ]  # fmt: skip
            self.up |= {thick, high}
            self.down.add(0.0)
        sketch = self.feature(f"{self.ids[f]}_sketch", "sketch", {
            "plane": "XZ", "geometry": geometry, **({"constraints": constraints} if constraints else {}),
        }, solid=False)  # fmt: skip
        self.feature(self.ids[f], "extrude", {"length": w, "reversed": True}, sketch=sketch)  # fmt: skip

    def _face(self, f: str, side: str | None, z: float | None) -> dict[str, Any] | None:
        """The rule that finds the face. ``z``: its height, for a face that looks up or down."""
        if side is None:
            return None
        normal = _NORMAL[side]
        if normal[1] != "Z":
            return {"normal": normal, "at": "max"}
        if z is None:
            return None
        levels = self.up if normal == "+Z" else self.down
        first, last = (max(levels), min(levels)) if normal == "+Z" else (min(levels), max(levels))  # fmt: skip
        if abs(z - first) < _EPS:
            at: Any = "max"
        elif abs(z - last) < _EPS:
            at = "min"
        else:
            at = {"offset": self.derived(f, "face_height", z)}
        return {"normal": normal, "at": at}

    def _height(self, f: str, side: str) -> float | None:
        """Z of the face on which a hole or boss starts."""
        part, box = self.part, self.part.box()
        if side not in ("top", "bottom", "inside_floor") or box is None:
            return None
        shell = part.shell
        if side == "inside_floor":
            wall = part.get(shell, "thickness") if shell else None
            level = None if wall is None else box[2][0] + wall
        elif part.round and shell is None:
            level = part.step_at(f, side)
        else:
            level = box[2][1] if side == "top" else box[2][0]
        if part.types[f] in HOLES and side != "bottom" and (boss := part.boss_under(f)):
            h, own = part.get(boss, "height"), part.choice(boss, "on")
            low = self._height(boss, own) if own else None
            return None if h is None or low is None else low + h
        return level

    def _boss(self, f: str) -> None:
        side = self.part.choice(f, "on")
        z = self._height(f, side) if side else None
        at = self.part.places(f)
        self._keep_xy(f)
        self.feature(self.ids[f], "boss", {
            "on": self._face(f, side, z), "diameter": self.diameter(f), "height": self.given(f, "height"),
            "positions": [self.point(f, "center", at[0] if at else None)],
        })  # fmt: skip
        h = self.part.get(f, "height")
        if z is not None and h is not None:
            if side == "bottom":
                self.down.add(z - h)
            else:
                self.up.add(z + h)

    def _keep_xy(self, f: str) -> None:
        """What the person said about the place, also when the part uses a calculated one."""
        for key in ("x", "y", "angle", "edge_distance"):
            if f"{f}.{key}" in self.check.values:
                self.given(f, key)

    def _hole(self, f: str) -> None:
        part, kind = self.part, self.check.types[f]
        self._keep_xy(f)
        on = part.choice(f, "on")
        special = any(part.get(f, k) is not None for k in ("depth", "counterbore_diameter", "countersink_diameter"))  # fmt: skip
        z: float | None = None
        if self.check.types[part.base] == "angle":
            face = self._leg_face(f, on)
        else:
            side = on or (None if special else "top" if part.round else None)
            z = self._height(f, side) if side else None
            face = self._face(f, side, z)
        at = part.places(f)
        ring = kind == "hole_circle" and part.round
        places = at[:1] if at and ring else at
        many = places is not None and len(places) > 1
        parameters: dict[str, Any] = {
            "placement": None if face is None else {"on": face},
            "positions": None if places is None else [
                self.point(f, f"center_{i}" if many else "center", p) for i, p in enumerate(places, 1)
            ],
        }  # fmt: skip
        if part.choice(f, "use") == "tapped":
            size = part.choice(f, "thread")
            parameters["thread"] = {"size": size} if size else None
        else:
            parameters["diameter"] = self.diameter(f)
        for entry, second in (("counterbore", "depth"), ("countersink", "angle")):
            if any(f"{f}.{entry}_{k}" in self.check.values for k in ("diameter", second)):  # fmt: skip
                parameters[entry] = {k: self.given(f, f"{entry}_{k}") for k in ("diameter", second)}  # fmt: skip
        extent = part.choice(f, "extent")
        if extent == "one_wall" and part.shell:
            self.given(part.shell, "thickness")
            parameters["depth"] = {"ref": f"{self.ids[part.shell]}_thickness"}
        elif f"{f}.depth" in self.check.values or extent != "through":
            parameters["depth"] = self.given(f, "depth")
        else:
            parameters["through_all"] = True
        id_ = self.feature(self.ids[f], "hole", parameters)
        self._hole_levels(f, z, on)
        if kind != "hole":
            count = self.given(f, "count")
            if ring:
                self.radius(f, "circle_")
                if f"{f}.start_angle" in self.check.values:
                    self.given(f, "start_angle")
                assumed = any(a.id == "circle_all_round" and a.feature == f for a in self.check.assumed)  # fmt: skip
                all_round = part.choice(f, "spread") == "all_round"
                turn = self._put(f"{self.ids[f]}_full_circle", f, "full_circle", 360.0 if all_round else None, "deg", "default" if assumed else "user")  # fmt: skip
                self.feature(f"{id_}_pattern", "polar_pattern", {
                    "features": [id_], "axis": "Z", "angle": turn, "count": count,
                }, after=[])  # fmt: skip

    def _leg_face(self, f: str, on: str | None) -> dict[str, Any] | None:
        special = any(self.part.get(f, k) is not None for k in ("depth", "counterbore_diameter", "countersink_diameter"))  # fmt: skip
        side = self.part.choice(f, "side") or (None if special else "outside")
        if on is None or side is None:
            return None
        letter = "Z" if on == "flat_leg" else "X"
        if side == "outside":
            return {"normal": f"-{letter}", "at": "max"}
        return {"normal": f"+{letter}", "at": "min"}

    def _hole_levels(self, f: str, z: float | None, side: str | None) -> None:
        """The floor of a hole and the seat of a counterbore are faces too."""
        if z is None:
            return
        sign, levels = (1, self.down) if side == "bottom" else (-1, self.up)
        for key in ("depth", "counterbore_depth"):
            if (d := self.part.get(f, key)) is not None:
                levels.add(z + sign * d)

    def _keyway(self, f: str) -> None:
        id_, part = self.ids[f], self.part
        width, depth = self.given(f, "width"), self.given(f, "depth")
        length, distance = self.given(f, "length"), self.given(f, "end_distance")
        at = part.keyway(f)
        radius = self.derived(f, "shaft_radius", at[2] if at else None)
        asked = {q.field for q in self.check.questions}
        angle = part.get(f, "angle")
        if angle is None and f"{f}.angle" not in asked:
            angle = KEYWAY_ANGLE
        elif angle is not None:
            self.given(f, "angle")
        plane, turn = "XZ", None if angle is None else (angle - KEYWAY_ANGLE + 180) % 360 - 180  # fmt: skip
        turn = 180.0 if turn == -180 else turn
        after: list[str] = []
        if turn is None or abs(turn) > _EPS:
            # First turned about the axis of the shaft, then moved out to its surface.
            plane = self.feature(f"{id_}_turned", "datum_plane", {
                "plane": "XZ", "offset": dict(_ZERO), "tilt": {"axis": "y", "angle": self.derived(f, "turn", turn, "deg")},
            }, solid=False)  # fmt: skip
            after = [plane]
        surface = self.feature(f"{id_}_plane", "datum_plane", {"plane": plane, "offset": radius}, after=after, solid=False)  # fmt: skip
        geometry, constraints = None, None
        if at:
            low, high = at[0], at[1]
            plain = part.choice(f, "from_end") == "first" and part.choice(f, "distance_to") == "center"  # fmt: skip
            start = distance if plain else self.derived(f, "first_center", low)
            centers = length if part.choice(f, "length_measured") == "centers" else self.derived(f, "between_centers", high - low)  # fmt: skip
            a, b = {"geometry": 0, "part": "start"}, {"geometry": 0, "part": "end"}
            line = {"type": "line", "start": _at(0, 0), "end": _at(0, 10), "construction": True}  # fmt: skip
            geometry = [
                {"type": "slot", "start": {"x": dict(_ZERO), "y": start},
                 "end": {"x": dict(_ZERO), "y": self.derived(f, "second_center", high)}, "width": width},
                line,
            ]  # fmt: skip
            constraints = [
                {"type": "vertical", "a": a, "b": {"geometry": 1, "part": "start"}}, {"type": "vertical", "a": a, "b": b},
                _distance(start, a) | {"axis": "y"}, _distance(centers, a, b),
                {"type": "diameter", "value": width, "a": {"geometry": 0, "part": "arc"}},
                {"type": "fix", "a": {"geometry": 1, "part": "start"}}, {"type": "fix", "a": {"geometry": 1, "part": "end"}},
            ]  # fmt: skip
        sketch = self.feature(f"{id_}_sketch", "sketch", {
            "plane": surface, "geometry": geometry, **({"constraints": constraints} if constraints else {}),
        }, after=[surface], solid=False)  # fmt: skip
        self.feature(id_, "pocket", {"length": depth}, sketch=sketch)

    def _shell(self, f: str) -> None:
        side = self.part.choice(f, "open_side")
        how = self.part.choice(f, "sizes")
        self.feature(self.ids[f], "shell", {
            "open_faces": None if side is None else [{"normal": _NORMAL[side], "at": "max"}],
            "thickness": self.given(f, "thickness"),
            "direction": None if how is None else "inward" if how == "outside" else "outward",
        })  # fmt: skip
        box, t = self.part.box(), self.part.get(f, "thickness")
        if box is None or t is None or side is None:
            return
        low, high = box[2]
        self.up, self.down = {high}, {low}
        if side != "bottom":
            self.up.add(low + t)
        if side != "top":
            self.down.add(high - t)

    def _edges(self, f: str, type_: str, key: str) -> None:
        where = self.part.choice(f, "edges")
        selector = {
            "upright": {"kind": "parallel_to_axis", "axis": "Z", "expected_count": 4},
            "top_outline": {"kind": "loop", "on": {"normal": "+Z", "at": "max"}, "loop": "outer"},
            "bottom_outline": {"kind": "loop", "on": {"normal": "-Z", "at": "max"}, "loop": "outer"},
        }.get(where or "")  # fmt: skip
        self.feature(self.ids[f], type_, {"selector": selector, key: self.given(f, key)})  # fmt: skip

    def _fillet(self, f: str) -> None:
        self._edges(f, "fillet", "radius")

    def _chamfer(self, f: str) -> None:
        self._edges(f, "chamfer", "size")

    # ---- the document
    def document(self, name: str) -> PartIR:
        origin = "center of the first end face" if self.part.round else "left front bottom corner"  # fmt: skip
        ir = parse_cad_ir(
            {
                "schema_version": "0.3",
                "document": {"document_type": "part", "name": name, "units": "mm"},
                "coordinate_systems": [
                    {"id": _FRAME, "origin": origin, "axes": "Z up, X and Y in the foot of the part", "handedness": "right"}
                ],
                "parameters": list(self.parameters.values()),
                "features": self.features,
                "metadata": {
                    "assumed": [a.text for a in self.check.assumed], "conventions": self.check.conventions,
                    "quotes": self.quotes,
                },
            }
        )  # fmt: skip
        assert isinstance(ir, PartIR)
        return ir


def _at(x: float, y: float) -> dict[str, Any]:
    return {"x": {"value": x, "unit": "mm"}, "y": {"value": y, "unit": "mm"}}


def _polyline(points: list[tuple[float, float]]) -> dict[str, Any]:
    ends = [*points[1:], points[0]]
    return {"type": "polyline", "start": _at(*points[0]), "segments": [{"type": "line", "end": _at(*p)} for p in ends]}  # fmt: skip


def _edge(segment: int, part: str = "edge") -> dict[str, Any]:
    return {"geometry": 0, "segment": segment, "part": part}


def _distance(value: Any, a: dict[str, Any], b: dict[str, Any] | None = None) -> dict[str, Any]:  # fmt: skip
    return {"type": "distance", "value": value, "a": a, **({"b": b} if b else {})}


def _square(points: list[tuple[float, float]]) -> list[dict[str, Any]]:
    """Each side of the outline is level or upright."""
    ends = [*points[1:], points[0]]
    return [
        {"type": "horizontal" if math.isclose(p[1], q[1]) else "vertical", "a": _edge(i)}
        for i, (p, q) in enumerate(zip(points, ends, strict=True))
    ]  # fmt: skip
