"""Dependency graph over a C15 inspection, and which feature owns a parameter."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from common.errors import CADError, ErrorCode

_OWN_PARAMS = {  # feature type -> (parameter name, key inside ``parameters``)
    "pad": ("length", "length_mm"),
    "pocket": ("length", "length_mm"),
    "fillet": ("radius", "radius_mm"),
    "chamfer": ("size", "size_mm"),
}


def feature_map(inspection: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """``{feature id: feature dict}`` in the body's feature order."""
    return {f["id"]: f for f in inspection.get("features", [])}


def dependency_map(inspection: Mapping[str, Any]) -> dict[str, list[str]]:
    """``{feature id: [upstream ids]}``; upstream ids that are not features (datum planes) are dropped."""
    feats = feature_map(inspection)
    return {fid: [u for u in f.get("upstream", []) if u in feats] for fid, f in feats.items()}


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


def owner_of(inspection: Mapping[str, Any], feature_id: str, parameter: str) -> tuple[str, float | None]:
    """The feature that really holds ``parameter`` and its current value (mm), as ``modify_parameter`` resolves it.

    A sketch holds its dimensional constraints. A pad or pocket holds ``length`` and otherwise
    delegates to its profile sketch (first upstream). A fillet holds ``radius``, a chamfer ``size``.

    Raises:
        CADError: ``NOT_FOUND`` when the feature or the parameter does not exist. Nothing is guessed.
    """
    feats = feature_map(inspection)
    feat = feats.get(feature_id)
    if feat is None:
        raise CADError(ErrorCode.NOT_FOUND, f"Feature {feature_id!r} does not exist.")
    ftype = feat.get("type")
    params = feat.get("parameters") or {}
    if ftype in _OWN_PARAMS and _OWN_PARAMS[ftype][0] == parameter:
        value = params.get(_OWN_PARAMS[ftype][1])
        return feature_id, None if value is None else float(value)
    sketch = feat
    if ftype in ("pad", "pocket"):
        upstream = [u for u in feat.get("upstream", []) if feats.get(u, {}).get("type") == "sketch"]
        if not upstream:
            raise CADError(ErrorCode.INVALID_OPERATION, f"Feature {feature_id!r} has no profile sketch.")
        sketch = feats[upstream[0]]
    if sketch.get("type") == "sketch":
        dims = (sketch.get("parameters") or {}).get("dimensions") or {}
        if parameter in dims:
            return sketch["id"], float(dims[parameter])
    raise CADError(ErrorCode.NOT_FOUND, f"Feature {feature_id!r} has no parameter {parameter!r}.")


def parameter_names(inspection: Mapping[str, Any]) -> dict[str, Sequence[str]]:
    """``{feature id: addressable parameter names}``, used to ask the user which one they mean."""
    out: dict[str, list[str]] = {}
    for fid, feat in feature_map(inspection).items():
        names: list[str] = []
        if feat.get("type") in _OWN_PARAMS:
            names.append(_OWN_PARAMS[feat["type"]][0])
        if feat.get("type") == "sketch":
            names.extend((feat.get("parameters") or {}).get("dimensions") or {})
        out[fid] = names
    return out
