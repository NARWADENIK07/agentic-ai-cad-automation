"""Edges chosen by a rule: find them, and choose them again after a change (F04; F38, D-093).

FreeCAD's own edge names are used at once and never trusted across a change: it renames the edges along a pad when
the pad changes. So a fillet or chamfer keeps the rule that chose its edges, and how many there were.
"""

from .common import _Failure
from .placement import (
    _one_face,
    _planar_face_extreme,
    _rule_of,
    _solid_before,
    _store_rule,
)
from .validation import _exact_box


_AXES = {"X": (1, 0, 0), "Y": (0, 1, 0), "Z": (0, 0, 1)}

_DRESSED = ("PartDesign::Fillet", "PartDesign::Chamfer")

# Messages are cut at 300 characters, and a name can have 64: tests/unit/test_runtime_messages.py
_WAY_OUT = "Nothing was saved. Go back to the revision before the rounding, change the size there, and round again."  # fmt: skip


def _all_edges_of(faces, shape):
    """Indices in ``shape`` of the edges of some faces or wires."""
    index = set()
    for face in faces:
        for edge in face.Edges:
            for i, e in enumerate(shape.Edges):
                if e.isSame(edge):
                    index.add(i)
    return index


def _is_round(wire, diameter, tol):
    """True for a full circle of ``diameter``, also when it consists of several arcs."""
    if not wire.isClosed():
        return False
    curves = [e.Curve for e in wire.Edges]
    if any(type(c).__name__ != "Circle" for c in curves):
        return False
    center = curves[0].Center
    return all(
        abs(2.0 * c.Radius - diameter) <= tol and (c.Center - center).Length <= tol
        for c in curves
    )


def _loops_of(face, selector, tol):
    """The loops of a planar face that the selector names: its outline, or its round openings of one diameter."""
    outline = face.OuterWire
    if selector["loop"] == "outer":
        return [outline]
    inside = [w for w in face.Wires if not w.isSame(outline)]
    return [w for w in inside if _is_round(w, selector["diameter"], tol)]


def _check_loops(App, shape, selector, tol, owner):
    """When the feature is made: one loop, or as many edges as the request itself says. Nothing is picked."""
    if selector["kind"] != "loop" or selector["loop"] == "outer":
        return
    face, _ = _one_face(App, shape, selector["on"], tol, owner)
    count = len(_loops_of(face, selector, tol))
    if count == 0:
        raise _Failure(
            "INVALID_OPERATION",
            "The face chosen for %r has no round inner loop of diameter %g mm."
            % (owner, selector["diameter"]),
            {"reason": "loop_not_found", "feature_id": owner, "matched": 0},
        )
    if count > 1 and selector.get("expected_count") is None:
        raise _Failure(
            "INVALID_OPERATION",
            "The face chosen for %r has %d round inner loops of diameter %g mm, so none is picked. "
            "To take them all, give their number of edges as expected_count."
            % (owner, count, selector["diameter"]),
            {"reason": "loop_not_unique", "feature_id": owner, "matched": count},
        )


def _select_edges(shape, selector, tol, owner=""):
    """Resolve an EdgeSelector against ``shape``. Returns sorted 0-based edge indices.

    ``face`` and ``loop`` raise when their face rule does not match exactly one face.
    """
    import FreeCAD as App
    import Part

    V = App.Vector
    kind = selector["kind"]
    found = set()
    if kind == "parallel_to_axis":
        axis = V(*_AXES[selector["axis"]])
        for i, edge in enumerate(shape.Edges):
            if type(edge.Curve).__name__ != "Line" or len(edge.Vertexes) != 2:
                continue
            if any(edge.isSeam(f) for f in shape.ancestorsOfType(edge, Part.Face)):
                continue  # a cylinder's seam line is a parametrisation artefact, not an edge
            d = edge.Vertexes[1].Point - edge.Vertexes[0].Point
            if d.Length > 1e-9 and abs(d.dot(axis)) / d.Length > 1.0 - 1e-9:
                found.add(i)
    elif kind == "face_normal":
        sign = 1.0 if selector["normal"][0] == "+" else -1.0
        direction = V(*_AXES[selector["normal"][1]]) * sign
        found = _all_edges_of(_planar_face_extreme(shape, direction, tol), shape)
    elif kind == "bbox_corner":
        box = _exact_box(shape)
        corner = V(
            box.XMin if selector["x"] == "min" else box.XMax,
            box.YMin if selector["y"] == "min" else box.YMax,
            box.ZMin if selector["z"] == "min" else box.ZMax,
        )
        for i, edge in enumerate(shape.Edges):
            if any((v.Point - corner).Length <= tol for v in edge.Vertexes):
                found.add(i)
    elif kind == "face":
        face, _ = _one_face(App, shape, selector["on"], tol, owner)
        found = _all_edges_of([face], shape)
    elif kind == "loop":
        face, _ = _one_face(App, shape, selector["on"], tol, owner)
        found = _all_edges_of(
            _loops_of(face, selector, tol), shape
        )  # a wire has Edges too
    else:
        raise _Failure("INVALID_PARAMETERS", "Unsupported edge selector.")
    return sorted(found)


def _edge_names(indices):
    return ["Edge%d" % (i + 1) for i in indices]


def _store_edge_rule(feature, selector, count):
    rule = {k: v for k, v in selector.items() if k != "expected_count" and v is not None}  # fmt: skip
    _store_rule(feature, {"edges": rule, "count": count})


def _check_edge_rules_apply(body, tol):
    """Before a change: every stored rule must still give the edges that its feature has.

    It does not when a person chose other edges in FreeCAD. Applying the rule would then undo their work.
    """
    for obj in body.Group:
        rule = _rule_of(obj) if obj.TypeId in _DRESSED else None
        if rule is None:
            continue
        before = _solid_before(body, obj)
        try:
            found = (
                _select_edges(before.Shape, rule["edges"], tol, obj.Name)
                if before
                else []
            )
        except _Failure:  # the rule does not even find its face
            found = []
        if set(_edge_names(found)) != set(obj.Base[1]):
            raise _Failure(
                "INVALID_OPERATION",
                "The edges of %r are not the ones its stored rule gives, so they were changed outside the studio. %s"
                % (obj.Name, _WAY_OUT),
                {"reason": "edges_not_by_rule", "feature_id": obj.Name},
            )


def _choose_edges_again(doc, before, obj, rule, tol):
    """Give ``obj`` the edges its rule finds on the solid ``before`` it. Another number of edges, or other edges, is refused."""
    names = list(obj.Base[1])
    if rule is None:
        if any(n.startswith("?") for n in names):  # FreeCAD lost them
            raise _Failure(
                "INVALID_OPERATION",
                "The edges of %r must be chosen again, but this part was rounded before the studio saved how. %s"
                % (obj.Name, _WAY_OUT),
                {"reason": "edge_rule_missing", "feature_id": obj.Name},
            )  # fmt: skip
        return
    try:
        found = _select_edges(before.Shape, rule["edges"], tol, obj.Name)
    except _Failure as failure:  # no face, or more than one
        raise _Failure(
            failure.code, "%s %s" % (failure.message, _WAY_OUT), failure.details
        )
    if len(found) != rule["count"]:
        raise _Failure(
            "INVALID_OPERATION",
            "After this change the rule for the edges of %r finds %d edges instead of %d. %s"
            % (obj.Name, len(found), rule["count"], _WAY_OUT),
            {
                "reason": "edge_count_changed" if found else "edges_not_found",
                "feature_id": obj.Name,
                "matched": len(found),
                "expected": rule["count"],
            },
        )  # fmt: skip
    still_there = {
        n for n in names if not n.startswith("?")
    }  # FreeCAD follows these itself
    if still_there - set(_edge_names(found)):
        raise _Failure(
            "INVALID_OPERATION",
            "After this change the rule for the edges of %r finds other edges than the ones it has now. %s"
            % (obj.Name, _WAY_OUT),
            {"reason": "edges_moved", "feature_id": obj.Name},
        )
    if names != _edge_names(found):
        obj.Base = (before, _edge_names(found))
        doc.recompute()
