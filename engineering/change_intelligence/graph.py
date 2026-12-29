"""Dependency graph over a C15 inspection, and which feature owns a parameter."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from common.errors import CADError, ErrorCode

# feature type -> its own lengths; the value of ``name`` is ``parameters["<name>_mm"]``
_OWN_PARAMS: dict[str, tuple[str, ...]] = {
    "pad": ("length",),
    "pocket": ("length",),
    "fillet": ("radius",),
    "chamfer": ("size",),
    "datum_plane": ("offset",),
    "boss": ("height",),
    "shell": ("thickness",),
    "hole": (
        "diameter",
        "depth",
        "counterbore_diameter",
        "counterbore_depth",
        "countersink_diameter",
    ),
    "linear_pattern": ("spacing", "spacing_2"),
}
_WITH_SKETCH = ("pad", "pocket", "revolve", "groove", "boss", "hole")


def feature_map(inspection: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """``{feature id: feature dict}`` in the body's feature order."""
    return {f["id"]: f for f in inspection.get("features", [])}


def dependency_map(inspection: Mapping[str, Any]) -> dict[str, list[str]]:
    """``{feature id: [upstream ids]}``; upstream ids that are not features (datum planes) are dropped."""
    feats = feature_map(inspection)
    return {
        fid: [u for u in f.get("upstream", []) if u in feats]
        for fid, f in feats.items()
    }


def affected_by(inspection: Mapping[str, Any], feature_id: str) -> list[str]:
    """``feature_id`` and every feature that depends on it, transitively, in feature order."""
    deps = dependency_map(inspection)
    if feature_id not in deps:
        raise CADError(ErrorCode.NOT_FOUND, f"Feature {feature_id!r} does not exist.")
    hit = {feature_id}
    changed = True
    while changed:
        changed = False
        for fid, parents in deps.items():
            if fid not in hit and any(p in hit for p in parents):
                hit.add(fid)
                changed = True
    return [fid for fid in deps if fid in hit]


def affected_by_all(
    inspection: Mapping[str, Any], feature_ids: Sequence[str]
) -> list[str]:
    """``affected_by`` for several edited features, each feature once, in the body's order."""
    found = {fid for edited in feature_ids for fid in affected_by(inspection, edited)}
    return [fid for fid in feature_map(inspection) if fid in found]


def owner_of(
    inspection: Mapping[str, Any], feature_id: str, parameter: str
) -> tuple[str, float | None]:
    """The feature that really holds ``parameter`` and its current value (mm), as ``modify_parameter`` resolves it.

    A sketch holds its dimensional constraints. A pad or pocket holds ``length`` and otherwise
    delegates to its profile sketch (first upstream), as a revolve or groove does. A datum plane holds ``offset``. A fillet holds ``radius``, a chamfer ``size``.
    A boss, a shell, a hole with a wider entry or a thread, and a linear pattern hold the lengths in ``_OWN_PARAMS``.

    Raises:
        CADError: ``NOT_FOUND`` when the feature or the parameter does not exist. Nothing is guessed.
    """
    feats = feature_map(inspection)
    feat = feats.get(feature_id)
    if feat is None:
        raise CADError(ErrorCode.NOT_FOUND, f"Feature {feature_id!r} does not exist.")
    ftype = feat.get("type")
    params = feat.get("parameters") or {}
    if parameter in _OWN_PARAMS.get(str(ftype), ()):
        value = params.get(f"{parameter}_mm")
        # a feature type with several lengths has only some of them; one that is absent is no parameter
        if value is not None or len(_OWN_PARAMS[str(ftype)]) == 1:
            return feature_id, None if value is None else float(value)
        raise CADError(
            ErrorCode.NOT_FOUND,
            f"Feature {feature_id!r} has no parameter {parameter!r}.",
        )
    sketch = feat
    if ftype in _WITH_SKETCH:
        upstream = [
            u
            for u in feat.get("upstream", [])
            if feats.get(u, {}).get("type") == "sketch"
        ]
        if not upstream:
            raise CADError(
                ErrorCode.INVALID_OPERATION,
                f"Feature {feature_id!r} has no profile sketch.",
            )
        sketch = feats[upstream[0]]
    if sketch.get("type") == "sketch":
        dims = (sketch.get("parameters") or {}).get("dimensions") or {}
        if parameter in dims:
            return sketch["id"], float(dims[parameter])
    raise CADError(
        ErrorCode.NOT_FOUND, f"Feature {feature_id!r} has no parameter {parameter!r}."
    )


def parameter_names(inspection: Mapping[str, Any]) -> dict[str, Sequence[str]]:
    """``{feature id: addressable parameter names}``, used to ask the user which one they mean."""
    out: dict[str, list[str]] = {}
    for fid, feat in feature_map(inspection).items():
        names: list[str] = []
        own, params = (
            _OWN_PARAMS.get(str(feat.get("type")), ()),
            feat.get("parameters") or {},
        )
        names.extend(
            n for n in own if len(own) == 1 or params.get(f"{n}_mm") is not None
        )
        if feat.get("type") == "sketch":
            names.extend((feat.get("parameters") or {}).get("dimensions") or {})
        out[fid] = names
    return out


def _norm(text: str) -> str:
    """``Hole Diameter (used by x)`` -> ``hole_diameter``: lower case, words joined by ``_``, label suffix dropped."""
    text = text.split(" (", 1)[0].strip().lower()
    return "_".join(text.replace("-", " ").replace("_", " ").split())


def addressable_parameters(inspection: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Every parameter that ``modify_parameter`` can set, as ``{feature_id, parameter, value_mm, label}``.

    Sketch dimensions are addressed on the sketch; the label names the feature that uses the sketch.
    """
    feats = feature_map(inspection)
    users: dict[str, str] = {}
    for fid, feat in feats.items():
        for up in feat.get("upstream", []):
            if feats.get(up, {}).get("type") == "sketch":
                users.setdefault(up, fid)
    found: list[dict[str, Any]] = []
    for fid, feat in feats.items():
        params = feat.get("parameters") or {}
        for name in _OWN_PARAMS.get(str(feat.get("type")), ()):
            key = f"{name}_mm"
            if params.get(key) is not None:
                found.append(
                    {
                        "feature_id": fid,
                        "parameter": name,
                        "value_mm": float(params[key]),
                        "label": f"{fid}.{name}",
                    }
                )
        for name, value in (
            (params.get("dimensions") or {}) if feat.get("type") == "sketch" else {}
        ).items():
            used = f" (used by {users[fid]})" if fid in users else ""
            found.append(
                {
                    "feature_id": fid,
                    "parameter": name,
                    "value_mm": float(value),
                    "label": f"{fid}.{name}{used}",
                }
            )
    return found


def _qualified(wanted: str, p: dict[str, Any]) -> bool:
    """``hole_diameter`` names ``diameter`` of a feature whose id contains ``hole`` (or its user's id).

    The words before the parameter name must appear in the feature id or its label, so ``flange_radius``
    never silently means the radius of an unrelated fillet.
    """
    param = _norm(p["parameter"])
    if not wanted.endswith("_" + param):
        return False
    context = _norm(p["label"].replace(".", "_")).replace("_used_by_", "_")
    return all(word in context for word in wanted[: -len(param) - 1].split("_") if word)


DIMENSION_WORDS = ("length", "width", "height", "thickness")
_KINDS = {"box": "height", "plate": "thickness"}  # part -> its word for the pad length


def studio_part(inspection: Mapping[str, Any]) -> str | None:
    """``"box"`` or ``"plate"`` for a part whose sketch dimensions carry the studio's names, else ``None``."""
    names = {p["parameter"] for p in addressable_parameters(inspection)}
    kinds = [k for k in _KINDS if f"{k}_length" in names]
    return kinds[0] if len(kinds) == 1 else None


def find_dimension(
    inspection: Mapping[str, Any], name: str
) -> list[dict[str, Any]] | None:
    """What a plain size word means on a part (CH-8, D-072), or ``None`` when ``name`` is no such word.

    A part of the studio names its sketch dimensions ``box_length``, ``plate_width`` and so on; the height of
    a box and the thickness of a plate are the length of its pad. The bare word "length" is never the length
    of a pad. An empty list means: ask the user.
    """
    words = _norm(name).split("_")
    if words[-1] not in DIMENSION_WORDS or words[:-1] not in ([], ["box"], ["plate"]):
        return None
    word, said = words[-1], words[0] if len(words) == 2 else None
    every = addressable_parameters(inspection)
    feats = feature_map(inspection)
    sketch_dims = [p for p in every if feats[p["feature_id"]].get("type") == "sketch"]
    for kind, upright in _KINDS.items():
        if said not in (None, kind):
            continue
        base = {
            p["feature_id"] for p in sketch_dims if p["parameter"] == f"{kind}_length"
        }
        if len(base) != 1:
            continue
        if word in ("length", "width"):
            return [p for p in sketch_dims if p["parameter"] == f"{kind}_{word}"]
        if word != upright:
            return []
        return [
            p
            for p in every
            if feats[p["feature_id"]].get("type") == "pad"
            and base & set(feats[p["feature_id"]].get("upstream", []))
        ]
    return [p for p in sketch_dims if _norm(p["parameter"]) == "_".join(words)]


def find_parameter(inspection: Mapping[str, Any], name: str) -> list[dict[str, Any]]:
    """Parameters matching a user's wording, best rule first, never guessing between several.

    Rules, first one that finds anything wins: (1) ``feature.parameter`` exactly; (2) the parameter name
    exactly; (3) the user's name ends with ``_<parameter>`` and the words before it appear in the feature's
    name (``hole_diameter`` -> ``diameter`` of ``holes_sketch``).
    Names compare case-insensitively with spaces and hyphens as ``_``. The caller must treat zero or
    several results as a question for the user.
    """
    wanted = _norm(name)
    every = addressable_parameters(inspection)
    for rule in (
        lambda p: (
            f"{p['feature_id']}.{p['parameter']}".lower()
            == name.split(" (", 1)[0].strip().lower()
        ),
        lambda p: _norm(p["parameter"]) == wanted,
        lambda p: _qualified(wanted, p),
    ):
        hits = [p for p in every if rule(p)]
        if hits:
            return hits
    return []
