"""Parameter references inside feature parameters.

A feature parameter value is a literal (``{"value": 120, "unit": "mm"}``, a bool, a
string, a nested object or list) or a reference ``{"ref": "<parameter id>"}`` to a
CAD-IR ``Parameter``. ``None`` anywhere means "unknown".
"""

from __future__ import annotations

from typing import Any


def is_ref(value: Any) -> bool:
    return (
        isinstance(value, dict)
        and set(value) == {"ref"}
        and isinstance(value["ref"], str)
    )


def collect_refs(value: Any) -> set[str]:
    """Every parameter id referenced anywhere inside ``value``."""
    if is_ref(value):
        return {value["ref"]}
    if isinstance(value, dict):
        return (
            set().union(*(collect_refs(v) for v in value.values())) if value else set()
        )
    if isinstance(value, list):
        return set().union(*(collect_refs(v) for v in value)) if value else set()
    return set()


def contains_null(value: Any) -> bool:
    """True when ``value`` is ``None`` or holds a ``None`` at any depth (a ref is opaque)."""
    if value is None:
        return True
    if is_ref(value):
        return False
    if isinstance(value, dict):
        return any(contains_null(v) for v in value.values())
    if isinstance(value, list):
        return any(contains_null(v) for v in value)
    return False


def resolve(value: Any, quantities: dict[str, Any]) -> Any:
    """Replace every ref by ``quantities[id]`` (``{"value", "unit"}`` or a bare count)."""
    if is_ref(value):
        return quantities[value["ref"]]
    if isinstance(value, dict):
        return {k: resolve(v, quantities) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve(v, quantities) for v in value]
    return value
