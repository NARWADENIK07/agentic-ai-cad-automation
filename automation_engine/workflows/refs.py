"""References inside a workflow: detect, list, resolve (F27). The only arithmetic is a linear sum."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Any

from common.errors import CADError, ErrorCode

_TERM_KEYS = {"param", "scale"}


def _bad(path: str, reason: str) -> CADError:
    return CADError(
        ErrorCode.INVALID_PARAMETERS,
        "A workflow reference is not valid.",
        details={"path": path, "reason": reason},
    )


def is_ref(value: Any) -> bool:
    return isinstance(value, dict) and ("param" in value or "terms" in value)


def _number(x: Any) -> bool:
    return (
        isinstance(x, (int, float))
        and not isinstance(x, bool)
        and x == x
        and abs(x) != float("inf")
    )


def terms_of(ref: dict[str, Any], path: str) -> tuple[list[tuple[str, float]], float]:
    """Return ``([(param_id, scale), ...], offset)`` of a reference; raise ``INVALID_PARAMETERS`` when malformed."""
    if "terms" in ref:
        if set(ref) - {"terms", "offset"}:
            raise _bad(path, "unknown_key")
        raw = ref["terms"]
        offset = ref.get("offset", 0)
        if not isinstance(raw, list) or not 1 <= len(raw) <= 4 or not _number(offset):
            raise _bad(path, "bad_terms")
        out: list[tuple[str, float]] = []
        for i, term in enumerate(raw):
            if (
                not isinstance(term, dict)
                or set(term) - _TERM_KEYS
                or not isinstance(term.get("param"), str)
            ):
                raise _bad(f"{path}/terms/{i}", "bad_term")
            scale = term.get("scale", 1)
            if not _number(scale):
                raise _bad(f"{path}/terms/{i}", "bad_scale")
            out.append((term["param"], float(scale)))
        return out, float(offset)
    if set(ref) - _TERM_KEYS or not isinstance(ref.get("param"), str):
        raise _bad(path, "unknown_key")
    scale = ref.get("scale", 1)
    if not _number(scale):
        raise _bad(path, "bad_scale")
    return [(ref["param"], float(scale))], 0.0


def walk(value: Any, path: str = "") -> Iterator[tuple[str, dict[str, Any]]]:
    """Yield ``(json pointer, reference)`` for every reference inside ``value``."""
    if is_ref(value):
        yield path, value
    elif isinstance(value, dict):
        for k, v in value.items():
            yield from walk(v, f"{path}/{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from walk(v, f"{path}/{i}")


def used_params(value: Any, path: str = "") -> set[str]:
    return {name for p, ref in walk(value, path) for name, _ in terms_of(ref, p)[0]}


def resolve(value: Any, values: Mapping[str, float], path: str = "") -> Any:
    """Copy of ``value`` with every reference replaced by its number."""
    if is_ref(value):
        terms, offset = terms_of(value, path)
        total = offset + sum(scale * values[name] for name, scale in terms)
        return round(total, 9)
    if isinstance(value, dict):
        return {k: resolve(v, values, f"{path}/{k}") for k, v in value.items()}
    if isinstance(value, list):
        return [resolve(v, values, f"{path}/{i}") for i, v in enumerate(value)]
    return value
