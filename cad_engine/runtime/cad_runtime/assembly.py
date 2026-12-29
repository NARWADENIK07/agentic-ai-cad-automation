"""Assemblies (F23)."""

import json
import os

from .common import ASSEMBLY_NAME, _Failure, _part_path, _sha256_file
from .documents import _open_document
from .inspection import _component_root
from .validation import _check, _exact_box, _recompute_check, _report


# Two parts are far apart only when their boxes leave a gap of more than this (mm). It has to be larger than the error
# of the exact box: at most 0.0000001 mm where the size can be calculated by hand (D-097).
_FAR_APART_MM = 0.01


# ----------------------------------------------------------- assemblies (F23)
#
# Runs inside FreeCAD. Spike facts (docs/plan/features/F23_assemblies.md): a component is an
# ``App::Link`` to the root object of a saved part document; joints live in an
# ``Assembly::JointGroup``; a reference is ``[link, [face, face]]`` (a blank slot silently makes
# a joint that does nothing, so ``_reference_ok`` rejects it); ``asm.solve()`` returned 0 even for
# an impossible second fixed joint, so every joint is re-measured after the solve and a gap is a
# failed check. Degrees of freedom are not computed here (the app computes them from the joints).

ASSEMBLY_ANGULAR_TOL_DEG = 0.01

_NORMAL_AXIS = {
    "+X": (0, 1),
    "-X": (0, -1),
    "+Y": (1, 1),
    "-Y": (1, -1),
    "+Z": (2, 1),
    "-Z": (2, -1),
}

_JOINT_NAMES = {"fixed": "Fixed", "revolute": "Revolute", "slider": "Slider"}


def _assembly_modules():
    try:
        import Assembly  # noqa: F401
        import JointObject
    except Exception:
        raise _Failure(
            "CAPABILITY_UNSUPPORTED", "The FreeCAD Assembly workbench is not available."
        )
    return JointObject


def _assembly(doc):
    for obj in doc.Objects:
        if obj.TypeId == "Assembly::AssemblyObject":
            return obj
    raise _Failure("INVALID_OPERATION", "The document is not an assembly.")


def _links(asm):
    return [o for o in asm.Group if o.TypeId == "App::Link"]


def _joint_group(asm):
    for o in asm.Group:
        if o.TypeId == "Assembly::JointGroup":
            return o
    raise _Failure("INVALID_OPERATION", "The assembly has no joint group.")


def _joints(asm):
    group = _joint_group(asm)
    return [
        o for o in group.Group if hasattr(o, "JointType") and hasattr(o, "Reference1")
    ]


def _grounded_names(asm):
    names = set()
    for o in _joint_group(asm).Group:
        target = getattr(o, "ObjectToGround", None)
        if target is not None:
            names.add(target.Name)
    return names


def _component(asm, cid):
    for link in _links(asm):
        if link.Name == cid:
            return link
    raise _Failure(
        "NOT_FOUND", "Component %r is not in the assembly." % cid, {"component_id": cid}
    )


def _set_cad_props(link, source, sha, placement_stated):
    for name, kind, value in (
        ("CadSource", "App::PropertyString", source),
        ("CadSourceSha256", "App::PropertyString", sha),
        ("CadPlacementStated", "App::PropertyBool", placement_stated),
    ):
        if not hasattr(link, name):
            link.addProperty(kind, name, "CadStudio", "")
        setattr(link, name, value)


def _pose(link):
    yaw, pitch, roll = link.Placement.Rotation.getYawPitchRoll()
    base = link.Placement.Base
    return [base.x, base.y, base.z], [roll, pitch, yaw]


def _rotation(rot):
    import FreeCAD

    return FreeCAD.Rotation(rot["z"], rot["y"], rot["x"])


def _reference_ok(ref):
    """A joint reference is ``[object, [element, vertex]]`` with a real object and two non-empty names."""
    try:
        obj, subs = ref[0], ref[1]
        return (
            obj is not None
            and len(subs) == 2
            and all(isinstance(s, str) and s.strip() for s in subs)
        )
    except Exception:
        return False


def _select_face(link, selector, linear_tol):
    """The one planar face with this outward normal at this extreme position (component frame)."""
    import FreeCAD

    axis, sign = _NORMAL_AXIS[selector["normal"]]
    want = FreeCAD.Vector(*[sign if i == axis else 0 for i in range(3)])
    shape = link.getLinkedObject(True).Shape
    found = []
    for i, face in enumerate(shape.Faces):
        if face.Surface.TypeId != "Part::GeomPlane":
            continue
        u, v = face.Surface.parameter(face.CenterOfMass)
        if face.normalAt(u, v).dot(want) > 1 - 1e-6:
            found.append((face.CenterOfMass[axis], i))
    if not found:
        raise _Failure(
            "INVALID_OPERATION",
            "No planar face has that normal.",
            {"matched": 0, "component_id": link.Name, "selector": selector},
        )
    extreme = (max if selector["extreme"] == "max" else min)(p for p, _ in found)
    hits = [i for p, i in found if abs(p - extreme) <= linear_tol]
    if len(hits) != 1:
        raise _Failure(
            "INVALID_OPERATION",
            "The face selector must match exactly one face.",
            {
                "matched": len(hits),
                "expected": 1,
                "component_id": link.Name,
                "selector": selector,
            },
        )
    return "Face%d" % (hits[0] + 1)


def _joint_reference(App, asm, link, face):
    """The reference FreeCAD solves. 1.1 wants it rooted at the link; 1.0 only at the assembly (F32)."""
    if list(App.Version()[:2]) == ["1", "0"]:
        sub = "%s.%s" % (link.Name, face)
        return [asm, [sub, sub]]
    return [link, [face, face]]


def _reference_link(ref):
    """The component link a stored joint reference points at, in either form."""
    obj = ref[0]
    if obj.TypeId == "Assembly::AssemblyObject":
        return obj.Document.getObject(ref[1][0].split(".")[0])
    return obj


def _joint_measure(joint):
    """Connector gap (mm) and axis dot product of one joint in the current pose."""
    import FreeCAD

    a = _reference_link(joint.Reference1).Placement * joint.Placement1
    b = _reference_link(joint.Reference2).Placement * joint.Placement2
    z = FreeCAD.Vector(0, 0, 1)
    return (a.Base - b.Base).Length, a.Rotation.multVec(z).dot(b.Rotation.multVec(z))


def _joint_checks(joint_id, joint_type, gap, axis_dot, tol):
    # Same rule as engineering/assembly_engine/verify.joint_checks (a unit test keeps them equal).
    out = []
    aligned = abs(abs(axis_dot) - 1.0) <= 1e-6
    if joint_type in ("fixed", "revolute"):
        ok = gap <= tol
        msg = (
            ""
            if ok
            else (
                "Joint %r is not satisfied after solving: its connectors are %.3f mm apart. "
                "The joints of this component conflict or cannot all hold."
                % (joint_id, gap)
            )
        )
        out.append(
            _check(
                "joint_satisfied_%s" % joint_id,
                "joint",
                0.0,
                round(gap, 6),
                tol,
                "mm",
                ok,
                msg,
            )
        )
    msg = (
        ""
        if aligned
        else "Joint %r: the connector axes are not parallel after solving." % joint_id
    )
    out.append(
        _check(
            "joint_axes_%s" % joint_id,
            "joint",
            1.0,
            round(abs(axis_dot), 9),
            1e-6,
            "",
            aligned,
            msg,
        )
    )
    return out


def _joint_face_check(
    joint_id, joint_type, centre_a, normal_a, centre_b, normal_b, tol
):
    # Same rule as engineering/assembly_engine/verify.face_check (a unit test keeps them equal).
    import math

    check_id = "joint_faces_%s" % joint_id
    values = [centre_a, normal_a, centre_b, normal_b]
    if any(v is None or not all(math.isfinite(x) for x in v) for v in values):
        msg = "Joint %r: its faces could not be measured." % joint_id
        return _check(check_id, "joint", 0.0, None, tol, "mm", False, msg)
    delta = [b - a for a, b in zip(centre_a, centre_b)]
    if joint_type == "slider":
        along = sum(d * n for d, n in zip(delta, normal_a))
        delta = [d - along * n for d, n in zip(delta, normal_a)]
    gap = math.sqrt(sum(d * d for d in delta))
    facing = abs(sum(a * b for a, b in zip(normal_a, normal_b)) + 1.0) <= 1e-6
    msg = ""
    if not facing:
        msg = (
            "Joint %r: the selected faces do not face each other after solving."
            % joint_id
        )
    elif gap > tol:
        msg = "Joint %r: the selected faces are %.3f mm apart after solving." % (
            joint_id,
            gap,
        )
    return _check(check_id, "joint", 0.0, round(gap, 6), tol, "mm", not msg, msg)


def _face_in_world(asm, component_id, selector, tol):
    """(centre, outward normal) of the selected face in the current pose; (None, None) if unmeasurable."""
    try:
        link = _component(asm, component_id)
        name = _select_face(link, selector, tol)
        face = link.getLinkedObject(True).Shape.Faces[int(name[len("Face") :]) - 1]
        centre = face.CenterOfMass
        normal = face.normalAt(*face.Surface.parameter(centre))
        return (
            tuple(link.Placement.multVec(centre)),
            tuple(link.Placement.Rotation.multVec(normal)),
        )
    except Exception:  # noqa: BLE001 - an unmeasurable face is a failed check
        return None, None


def _solver_check(code):
    # Same rule as engineering/assembly_engine/verify.solver_check.
    if code == 0:
        return _check("solver_ok", "solver", 0, 0, 0, "", True)
    if code is None:
        return _check(
            "solver_ok", "solver", 0, None, 0, "", False, "The assembly was not solved."
        )
    return _check(
        "solver_ok",
        "solver",
        0,
        code,
        0,
        "",
        False,
        "The assembly solver reported a failure or conflict (code %s); the poses are not reliable."
        % code,
    )


def _solve(doc, asm):
    try:
        code = asm.solve()
    except Exception as exc:  # noqa: BLE001
        raise _Failure(
            "EXECUTION_FAILED",
            "The assembly solver raised an error: %s" % type(exc).__name__,
        )
    doc.recompute()
    return code


def _joint_report(asm, ctx):
    """Measured state of every joint, plus its C14 checks."""
    rows, checks = [], []
    for j in _joints(asm):
        gap, dot = _joint_measure(j)
        jtype = str(j.JointType).lower()
        sel = (
            json.loads(j.CadSelectors)
            if hasattr(j, "CadSelectors") and j.CadSelectors
            else {}
        )
        tol = ctx["linear_tol"]
        jc = _joint_checks(j.Name, jtype, gap, dot, tol)
        # What was asked for, not what was stored: the component ids and face selectors.
        ids = (
            sel.pop("component_a", None) or _reference_link(j.Reference1).Name,
            sel.pop("component_b", None) or _reference_link(j.Reference2).Name,
        )
        fa = _face_in_world(asm, ids[0], sel.get("a"), tol)
        fb = _face_in_world(asm, ids[1], sel.get("b"), tol)
        jc.append(_joint_face_check(j.Name, jtype, *fa, *fb, tol))
        checks.extend(jc)
        rows.append(
            {
                "id": j.Name,
                "type": jtype,
                "component_a": ids[0],
                "component_b": ids[1],
                "selectors": sel,
                "gap_mm": round(gap, 6),
                "axis_dot": round(dot, 9),
                "satisfied": all(c["status"] == "pass" for c in jc),
            }
        )
    return rows, checks


def _component_rows(asm, ctx):
    grounded = _grounded_names(asm)
    rows = []
    for link in _links(asm):
        pos, rot = _pose(link)
        shape = link.Shape
        solid = (not shape.isNull()) and bool(shape.Solids)
        source = getattr(link, "CadSource", "")
        recorded = getattr(link, "CadSourceSha256", "")
        path = os.path.join(ctx["workspace"], "documents", source + ".FCStd")
        changed = (
            bool(recorded) and os.path.isfile(path) and _sha256_file(path) != recorded
        )
        row = {
            "id": link.Name,
            "source_document": source,
            "source_sha256": recorded,
            "source_changed": changed,
            "grounded": link.Name in grounded,
            "placement_stated": bool(getattr(link, "CadPlacementStated", False)),
            "position_mm": pos,
            "rotation_deg": rot,
            "has_solid": solid,
            "volume_mm3": shape.Volume if solid else 0.0,
            "solid_count": len(shape.Solids) if not shape.isNull() else 0,
            "bounding_box_mm": None,
        }
        if solid:
            bb = _exact_box(shape)
            row["bounding_box_mm"] = {
                "min": [bb.XMin, bb.YMin, bb.ZMin],
                "max": [bb.XMax, bb.YMax, bb.ZMax],
                "size": [bb.XLength, bb.YLength, bb.ZLength],
            }
        rows.append(row)
    return rows


def _op_create_assembly(App, doc, params, ctx):
    _assembly_modules()
    asm = doc.addObject("Assembly::AssemblyObject", ASSEMBLY_NAME)
    asm.newObject("Assembly::JointGroup", "Joints")
    if params.get("label"):
        asm.Label2 = params["label"]
    checks = [
        _recompute_check(doc),
        _check(
            "assembly_present",
            "assembly",
            1,
            len([o for o in doc.Objects if o.TypeId == "Assembly::AssemblyObject"]),
            0,
            "",
            True,
        ),
        _check(
            "component_count",
            "assembly",
            0,
            len(_links(asm)),
            0,
            "",
            len(_links(asm)) == 0,
        ),
    ]
    return {"validation": _report(checks), "assembly": ASSEMBLY_NAME}


def _op_insert_component(App, doc, params, ctx):
    JointObject = _assembly_modules()
    asm = _assembly(doc)
    cid = params["component_id"]
    if any(link.Name == cid for link in _links(asm)):
        raise _Failure(
            "INVALID_OPERATION",
            "Component id %r is already used." % cid,
            {"component_id": cid},
        )
    path = _part_path(ctx, params["source_document"])
    source = _open_document(App, path)
    if any(o.TypeId == "Assembly::AssemblyObject" for o in source.Objects):
        raise _Failure(
            "INVALID_OPERATION",
            "Nested assemblies are not supported.",
            {"reason": "nested_assembly"},
        )
    root = _component_root(source)
    p = root.Placement
    if p.Base.Length > 1e-9 or abs(p.Rotation.Angle) > 1e-9:
        raise _Failure(
            "INVALID_OPERATION",
            "The part's root object is displaced from its origin; it cannot be linked safely.",
            {"reason": "component_root_displaced"},
        )
    before = len(_links(asm))
    link = asm.newObject("App::Link", cid)
    link.LinkedObject = root
    link.Label = cid
    _set_cad_props(link, params["source_document"], _sha256_file(path), False)
    if params.get("grounded"):
        ground = _joint_group(asm).newObject("App::FeaturePython", "ground_" + cid)
        JointObject.GroundedJoint(ground, link)
    checks = [
        _recompute_check(doc),
        _check(
            "component_count",
            "assembly",
            before + 1,
            len(_links(asm)),
            0,
            "",
            len(_links(asm)) == before + 1,
        ),
        _check(
            "component_linked_%s" % cid,
            "assembly",
            params["source_document"],
            link.getLinkedObject(True).Document.Name and params["source_document"],
            0,
            "",
            link.LinkedObject is not None,
        ),
    ]
    if params.get("grounded"):
        checks.append(
            _check(
                "component_grounded_%s" % cid,
                "assembly",
                True,
                cid in _grounded_names(asm),
                0,
                "",
                cid in _grounded_names(asm),
            )
        )
    data = {"validation": _report(checks), "component_id": cid}
    if link.Shape.isNull() or not link.Shape.Solids:
        ctx["warnings"].append(
            {
                "code": "COMPONENT_HAS_NO_SOLID",
                "message": "Component %r has no solid; it is skipped by the interference check."
                % cid,
            }
        )
    return data


def _op_place_component(App, doc, params, ctx):
    asm = _assembly(doc)
    cid = params["component_id"]
    link = _component(asm, cid)
    grounded = _grounded_names(asm)
    jointed = [
        j
        for j in _joints(asm)
        if cid
        in (_reference_link(j.Reference1).Name, _reference_link(j.Reference2).Name)
    ]
    if jointed and cid not in grounded:
        raise _Failure(
            "INVALID_OPERATION",
            "A component with joints is positioned by the solver; its pose cannot be set.",
            {"component_id": cid, "joints": [j.Name for j in jointed]},
        )
    pos = params["position"]
    link.Placement = App.Placement(
        App.Vector(pos["x"], pos["y"], pos["z"]), _rotation(params["rotation"])
    )
    link.CadPlacementStated = True
    code = _solve(doc, asm) if jointed else None
    mpos, _ = _pose(link)
    want = [pos["x"], pos["y"], pos["z"]]
    dist = sum((a - b) ** 2 for a, b in zip(mpos, want)) ** 0.5
    turned = (_rotation(params["rotation"]).inverted() * link.Placement.Rotation).Angle
    import math

    checks = [
        _recompute_check(doc),
        _check(
            "component_placed_%s" % cid,
            "placement",
            want,
            [round(v, 6) for v in mpos],
            ctx["linear_tol"],
            "mm",
            dist <= ctx["linear_tol"],
        ),
        _check(
            "component_rotated_%s" % cid,
            "placement",
            0.0,
            round(math.degrees(turned), 6),
            ASSEMBLY_ANGULAR_TOL_DEG,
            "deg",
            math.degrees(turned) <= ASSEMBLY_ANGULAR_TOL_DEG,
        ),
    ]
    if jointed:
        checks.append(_solver_check(code))
        rows, jc = _joint_report(asm, ctx)
        checks.extend(jc)
    return {"validation": _report(checks), "component_id": cid}


def _op_add_joint(App, doc, params, ctx):
    JointObject = _assembly_modules()
    asm = _assembly(doc)
    jid = params["joint_id"]
    if any(j.Name == jid for j in _joints(asm)):
        raise _Failure(
            "INVALID_OPERATION", "Joint id %r is already used." % jid, {"joint_id": jid}
        )
    link_a = _component(asm, params["component_a"])
    link_b = _component(asm, params["component_b"])
    face_a = _select_face(link_a, params["reference_a"], ctx["linear_tol"])
    face_b = _select_face(link_b, params["reference_b"], ctx["linear_tol"])
    before = len(_joints(asm))
    joint = _joint_group(asm).newObject("App::FeaturePython", jid)
    JointObject.Joint(joint, JointObject.JointTypes.index(_JOINT_NAMES[params["type"]]))
    joint.addProperty("App::PropertyString", "CadSelectors", "CadStudio", "")
    joint.CadSelectors = json.dumps(
        {
            "a": params["reference_a"],
            "b": params["reference_b"],
            "component_a": params["component_a"],
            "component_b": params["component_b"],
        }
    )
    joint.Reference1 = _joint_reference(App, asm, link_a, face_a)
    joint.Reference2 = _joint_reference(App, asm, link_b, face_b)
    refs_ok = _reference_ok(joint.Reference1) and _reference_ok(joint.Reference2)
    if not refs_ok:  # never keep a joint that FreeCAD would silently ignore
        raise _Failure(
            "INVALID_PARAMETERS", "A joint reference is empty.", {"joint_id": jid}
        )
    joint.Placement1 = joint.Proxy.findPlacement(joint, joint.Reference1, 0)
    joint.Placement2 = joint.Proxy.findPlacement(joint, joint.Reference2, 1)
    code = _solve(doc, asm)
    rows, jc = _joint_report(asm, ctx)
    checks = [
        _recompute_check(doc),
        _check(
            "joint_count",
            "assembly",
            before + 1,
            len(_joints(asm)),
            0,
            "",
            len(_joints(asm)) == before + 1,
        ),
        _check("joint_references_set_%s" % jid, "joint", True, refs_ok, 0, "", refs_ok),
        _solver_check(code),
        *jc,
    ]
    return {
        "validation": _report(checks),
        "joint_id": jid,
        "solver": {"code": code},
        "joints": rows,
    }


def _op_inspect_assembly(App, doc, params, ctx):
    asm = _assembly(doc)
    code = _solve(doc, asm)  # re-solved in memory only; the file is not written
    components = _component_rows(asm, ctx)
    joints, jc = _joint_report(asm, ctx)
    checks = [_recompute_check(doc), _solver_check(code), *jc]
    for row in components:
        if row["grounded"] and not row["placement_stated"]:
            checks.append(
                _check(
                    "grounded_placed_%s" % row["id"],
                    "placement",
                    True,
                    False,
                    0,
                    "",
                    False,
                    "Component %r is grounded but no placement was ever stated."
                    % row["id"],
                )
            )
        if row["source_changed"]:
            ctx["warnings"].append(
                {
                    "code": "SOURCE_CHANGED",
                    "message": "The part document of %r changed after it was inserted."
                    % row["id"],
                }
            )
        if not row["has_solid"]:
            ctx["warnings"].append(
                {
                    "code": "COMPONENT_HAS_NO_SOLID",
                    "message": "Component %r has no solid." % row["id"],
                }
            )
    in_joint = {j["component_a"] for j in joints} | {j["component_b"] for j in joints}
    for row in components:
        if not row["grounded"] and row["id"] not in in_joint:
            ctx["warnings"].append(
                {
                    "code": "COMPONENT_UNCONSTRAINED",
                    "message": "Component %r has no joint; it is free." % row["id"],
                }
            )
    return {
        "assembly": {
            "id": asm.Name,
            "component_count": len(components),
            "joint_count": len(joints),
        },
        "components": components,
        "joints": joints,
        "solver": {"code": code, "ok": code == 0},
        "validation": _report(checks),
    }


def _op_check_interference(App, doc, params, ctx):
    asm = _assembly(doc)
    margin = max(ctx["linear_tol"], _FAR_APART_MM)
    solids, not_checked = [], []
    for link in _links(asm):
        shape = link.Shape
        if shape.isNull() or not shape.Solids:
            not_checked.append(
                {"id": link.Name, "reason": "the component has no solid"}
            )
        else:
            solids.append((link.Name, shape, _exact_box(shape)))
    pairs, skipped = [], []
    for i in range(len(solids)):
        for j in range(i + 1, len(solids)):
            (na, sa, a), (nb, sb, b) = solids[i], solids[j]
            overlap = [
                min(a.XMax, b.XMax) - max(a.XMin, b.XMin),
                min(a.YMax, b.YMax) - max(a.YMin, b.YMin),
                min(a.ZMax, b.ZMax) - max(a.ZMin, b.ZMin),
            ]
            if min(overlap) < -margin:
                skipped.append(
                    {"a": na, "b": nb, "reason": "bounding boxes do not overlap"}
                )
                continue
            try:
                common = sa.common(sb)
                volume = common.Volume if not common.isNull() else 0.0
            except Exception:  # noqa: BLE001
                not_checked.append(
                    {
                        "id": "%s|%s" % (na, nb),
                        "reason": "the boolean intersection failed",
                    }
                )
                continue
            pairs.append(
                {
                    "a": na,
                    "b": nb,
                    "common_volume_mm3": volume,
                    "volume_a_mm3": sa.Volume,
                    "volume_b_mm3": sb.Volume,
                    "bbox_overlap_mm": [round(v, 6) for v in overlap],
                }
            )
    return {
        "pairs": pairs,
        "skipped_pairs": skipped,
        "not_checked": not_checked,
        "checked_pairs": len(pairs),
        "exact": True,
        "components": [n for n, _, _ in solids],
    }
