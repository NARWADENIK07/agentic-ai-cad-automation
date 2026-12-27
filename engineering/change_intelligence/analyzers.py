"""Downstream analyzers: what else a change might touch.

An analyzer takes an :class:`AnalysisContext` and returns a :class:`DownstreamItem`. A kind with no
registered analyzer, or one that raises, is reported ``not_analyzed`` with a reason. It is never
reported as an empty ``analyzed`` result. **To add an analyzer** (F23 assemblies, F24 drawings):
write ``def analyze(ctx) -> DownstreamItem`` and ``register("assemblies", analyze)``; no other file changes.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from engineering.change_intelligence.graph import affected_by_all
from engineering.change_intelligence.models import DownstreamItem

#: Kinds every report must list, in order.
REQUIRED_KINDS: tuple[str, ...] = (
    "features",
    "assemblies",
    "drawings",
    "exports",
    "references_in_other_documents",
)

_WHY = {
    "assemblies": "Assembly analysis is not available yet.",
    "drawings": "Drawing analysis is not available yet.",
    "exports": "Existing exports of this document were not looked up.",
    "references_in_other_documents": "Cross-document references are not analyzed yet.",
}


@dataclass(frozen=True)
class AnalysisContext:
    inspection_before: dict[str, Any]
    edited_feature: str
    document: str
    base_revision_id: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)
    more_edited: tuple[
        str, ...
    ] = ()  # CH-8: further features edited by the same request


Analyzer = Callable[[AnalysisContext], DownstreamItem]
_REGISTRY: dict[str, Analyzer] = {}


def register(kind: str, analyzer: Analyzer) -> None:
    _REGISTRY[kind] = analyzer


def registered() -> dict[str, Analyzer]:
    return dict(_REGISTRY)


def _features(ctx: AnalysisContext) -> DownstreamItem:
    ids = affected_by_all(ctx.inspection_before, (ctx.edited_feature, *ctx.more_edited))
    return DownstreamItem(kind="features", status="analyzed", items=ids)


register("features", _features)


def run_all(
    ctx: AnalysisContext, registry: dict[str, Analyzer] | None = None
) -> list[DownstreamItem]:
    """One item per required kind, plus any extra registered kind. Failures become ``not_analyzed``."""
    reg = _REGISTRY if registry is None else registry
    out: list[DownstreamItem] = []
    for kind in [*REQUIRED_KINDS, *[k for k in reg if k not in REQUIRED_KINDS]]:
        analyzer = reg.get(kind)
        if analyzer is None:
            out.append(
                DownstreamItem(
                    kind=kind,
                    status="not_analyzed",
                    reason=_WHY.get(kind, "No analyzer is registered."),
                )
            )
            continue
        try:
            item = analyzer(ctx)
        except Exception as exc:  # noqa: BLE001 - an analyzer must never break the report
            out.append(
                DownstreamItem(
                    kind=kind,
                    status="not_analyzed",
                    reason=f"Analyzer failed: {type(exc).__name__}.",
                )
            )
            continue
        out.append(item)
    return out
