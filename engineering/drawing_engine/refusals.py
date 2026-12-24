"""Plain words for a refused layout (F33, D-065). Pure Python.

The machine-readable part of a refusal is ``details`` (``reason``, ``views`` and so on) and does not depend on these
texts. Views are named as the sheet names them: "the isometric view", "section A", "detail B".
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Sequence

from engineering.drawing_engine.layout import LayoutError
from engineering.drawing_engine.models import scale_label
from engineering.drawing_engine.spec import DrawingSpec, ViewSpec


def _join(words: Sequence[str]) -> str:
    return (
        " and ".join(words)
        if len(words) < 3
        else f"{', '.join(words[:-1])} and {words[-1]}"
    )


def view_name(view: ViewSpec) -> str:
    """``the top view``, ``section A`` or ``detail B``."""
    if view.kind in ("section", "detail"):
        return f"{view.kind} {view.label}"
    return f"the {view.direction} view"


def view_names(ids: Iterable[str], views: Iterable[ViewSpec]) -> str:
    """The views with these ids in one phrase: ``the front and top views``, ``the top view and section A``."""
    known = {v.id: v for v in views}
    found = [known[i] for i in ids if i in known]
    plain = [str(v.direction) for v in found if v.kind not in ("section", "detail")]
    others = [view_name(v) for v in found if v.kind in ("section", "detail")]
    others += [f"the view {i!r}" for i in ids if i not in known]
    if len(plain) > 1 and not others:
        return f"the {_join(plain)} views"
    return _join([f"the {d} view" for d in plain] + others)


def upper_first(phrase: str) -> str:
    """``the top view`` -> ``The top view``."""
    return phrase[:1].upper() + phrase[1:]


def layout_refusal(error: LayoutError, spec: DrawingSpec) -> str:
    """Why the views of ``spec`` cannot be laid out, and what a person can do."""
    names, one = view_names(error.view_ids, spec.views), len(error.view_ids) == 1
    it, are, view_s = ("it", "is", "it") if one else ("them", "are", "they")
    if error.reason == "views_overlap":
        return (
            f"{upper_first(names)} overlap. Move one of them, or let the app place it."
        )
    if error.reason == "unknown_view":
        return f"{upper_first(names)} {are} not in this drawing, so {view_s} cannot have a position."
    if error.lined_up_with:
        by, single = (
            view_names(error.lined_up_with, spec.views),
            len(error.lined_up_with) == 1,
        )
        return (
            f"{upper_first(names)} must line up with {by}, and there is no room for {it} there. "
            f"Move {by}, or let the app place {'it' if single else 'them'}."
        )
    if error.reason == "view_outside_sheet":
        return (
            f"{upper_first(names)} {are} too close to the edge of the sheet or to its title block or notes. "
            f"Move {it}, or let the app place {it}."
        )
    if set(error.view_ids) <= set(spec.layout):
        # The given place is free, but it leaves the front, top or side view beside it no right place.
        return (
            f"{upper_first(names)} cannot stay there, because the front, top and side views must line up in the order "
            f"of the projection. Move {it}, or let the app place {it}."
        )
    if spec.scale == "auto":
        return f"There is no room for {names} on the {spec.sheet} sheet at any scale. Choose a larger sheet or fewer views."
    return f"There is no room for {names} on the {spec.sheet} sheet at scale {scale_label(spec.scale)}. Choose a smaller scale or fewer views."


def not_moved(placed: Collection[str], spec: DrawingSpec) -> str:
    """The sentence that says which views stay, because a person placed them in an earlier revision."""
    return f"The app does not move what a person has placed: {view_names(sorted(placed), spec.views)}."


__all__ = ["layout_refusal", "not_moved", "upper_first", "view_name", "view_names"]
