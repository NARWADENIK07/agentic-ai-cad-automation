"""Edges chosen by a rule: find them, and choose them again after a change (F04; F38, D-093).

FreeCAD's own edge names are used at once and never trusted across a change: it renames the edges along a pad when
the pad changes. So a fillet or chamfer keeps the rule that chose its edges, and how many there were.
"""

from .common import _Failure
from .placement import (
    _planar_face_extreme,
    _rule_of,
    _solid_before,
    _store_rule,
)


_AXES = {"X": (1, 0, 0), "Y": (0, 1, 0), "Z": (0, 0, 1)}

_DRESSED = ("PartDesign::Fillet", "PartDesign::Chamfer")

_WAY_OUT = (
    "Nothing was saved. Go back to the revision before the edges were rounded or chamfered, "
    "change the size there, and round or chamfer the edges again."
)


def _all_edges_of(faces, shape):
    index = set()
    for face in faces:
        for edge in face.Edges:
            for i, e in enumerate(shape.Edges):
                if e.isSame(edge):
                    index.add(i)
    return index


def _select_edges(shape, selector, tol):
    """Resolve an EdgeSelector against ``shape``. Returns sorted 0-based edge indices."""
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
        box = shape.BoundBox
        corner = V(
            box.XMin if selector["x"] == "min" else box.XMax,
            box.YMin if selector["y"] == "min" else box.YMax,
            box.ZMin if selector["z"] == "min" else box.ZMax,
        )
        for i, edge in enumerate(shape.Edges):
            if any((v.Point - corner).Length <= tol for v in edge.Vertexes):
                found.add(i)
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
        found = _select_edges(before.Shape, rule["edges"], tol) if before else []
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
                "This change needs the edges of %r to be chosen again, but the file does not say how they were "
                "chosen: it was made by an older version of the studio or in FreeCAD. %s" % (obj.Name, _WAY_OUT),
                {"reason": "edge_rule_missing", "feature_id": obj.Name},
            )  # fmt: skip
        return
    found = _select_edges(before.Shape, rule["edges"], tol)
    if len(found) != rule["count"]:
        raise _Failure(
            "INVALID_OPERATION",
            "After this change the rule for the edges of %r finds %s; it was made with %d. %s"
            % (obj.Name, "%d edges" % len(found) if found else "no edges", rule["count"], _WAY_OUT),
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
