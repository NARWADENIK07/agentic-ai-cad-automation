"""Pure graph functions over ``{feature_id: [dependency ids]}``. No models, no CAD."""

from __future__ import annotations

from collections.abc import Mapping, Sequence


class FeatureGraphError(ValueError):
    """The graph is not a valid DAG. ``kind`` is ``dangling``, ``duplicate`` or ``cycle``."""

    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message)
        self.kind = kind


def topological_order(deps: Mapping[str, Sequence[str]]) -> list[str]:
    """Dependencies first; ties keep the declaration order (stable, deterministic).

    Raises:
        FeatureGraphError: ``dangling`` for an unknown dependency, ``cycle`` for a loop
            (including a feature that depends on itself).
    """
    for fid, parents in deps.items():
        for parent in parents:
            if parent not in deps:
                raise FeatureGraphError(
                    "dangling", f"feature {fid!r} depends on unknown feature {parent!r}"
                )
    remaining = {fid: set(parents) for fid, parents in deps.items()}
    order: list[str] = []
    while remaining:
        ready = [fid for fid, parents in remaining.items() if not parents]
        if not ready:
            loop = ", ".join(sorted(remaining))
            raise FeatureGraphError(
                "cycle", f"features form a dependency cycle: {loop}"
            )
        fid = ready[0]  # dict order = declaration order
        order.append(fid)
        del remaining[fid]
        for parents in remaining.values():
            parents.discard(fid)
    return order


def ancestors(deps: Mapping[str, Sequence[str]], feature_id: str) -> set[str]:
    """Every feature ``feature_id`` depends on, directly or not. Assumes a valid DAG."""
    seen: set[str] = set()
    stack = list(deps.get(feature_id, ()))
    while stack:
        fid = stack.pop()
        if fid not in seen:
            seen.add(fid)
            stack.extend(deps.get(fid, ()))
    return seen
