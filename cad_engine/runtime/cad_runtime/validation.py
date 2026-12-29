"""The C14 checks and reports."""


# --------------------------------------------------------------- validator


def _exact_box(shape):
    """The outer box of ``shape`` for every size that is reported, compared or used to place something (D-096).

    FreeCAD's plain ``BoundBox`` can be off by many mm on ring and free-form surfaces, mostly too large. Where a length
    only has to be long enough, the plain one stays: this one takes some milliseconds for each such face.
    """
    plain = shape.BoundBox
    if not plain.isValid():  # no points at all: FreeCAD raises for the exact box
        return plain
    return shape.optimalBoundingBox(False, False)


def _check(check_id, kind, expected, measured, tolerance, unit, passed, message=""):
    return {
        "id": check_id,
        "type": kind,
        "expected": expected,
        "measured": measured,
        "tolerance": tolerance,
        "unit": unit,
        "status": "pass" if passed else "fail",
        "message": message,
    }


def validate_object(doc, obj, expectation, linear_tol, volume_rel):
    """Return a C14 report for one created object. Geometric checks only."""
    checks = []
    exists = doc.getObject(obj.Name) is not None
    checks.append(_check("object_exists", "state", True, exists, None, "", exists))

    state = list(obj.State)
    recompute_ok = "Invalid" not in state
    checks.append(
        _check(
            "recompute_ok",
            "state",
            True,
            recompute_ok,
            None,
            "",
            recompute_ok,
            "" if recompute_ok else "object state: %s" % ",".join(state),
        )
    )

    shape = obj.Shape
    has_shape = not shape.isNull()
    checks.append(
        _check("shape_present", "state", True, has_shape, None, "", has_shape)
    )
    if has_shape:
        valid = bool(shape.isValid())
        checks.append(_check("shape_valid", "state", True, valid, None, "", valid))
        solids = len(shape.Solids)
        checks.append(_check("solid_count", "count", 1, solids, 0, "", solids == 1))
        box = (
            shape.BoundBox
        )  # primitives only: it is exact for a box, cylinder, cone and ball
        for axis, measured, want in zip(
            ("x", "y", "z"),
            (box.XLength, box.YLength, box.ZLength),
            expectation["bbox"],
        ):
            checks.append(
                _check(
                    "bbox_" + axis,
                    "dimension",
                    want,
                    measured,
                    linear_tol,
                    "mm",
                    abs(measured - want) <= linear_tol,
                )
            )
        want_v = expectation["volume"]
        vol_tol = abs(want_v) * volume_rel
        checks.append(
            _check(
                "volume",
                "volume",
                want_v,
                shape.Volume,
                vol_tol,
                "mm^3",
                abs(shape.Volume - want_v) <= vol_tol,
            )
        )
    status = "pass" if all(c["status"] == "pass" for c in checks) else "fail"
    return {"status": status, "checks": checks}


def _report(checks):
    return {
        "status": "pass" if all(c["status"] == "pass" for c in checks) else "fail",
        "checks": checks,
    }


def _recompute_check(doc):
    doc.recompute()
    bad = [o.Name for o in doc.Objects if "Invalid" in o.State]
    return _check(
        "recompute_ok",
        "recompute",
        0,
        len(bad),
        0,
        "",
        not bad,
        "Invalid objects: %s" % bad[:5] if bad else "",
    )
