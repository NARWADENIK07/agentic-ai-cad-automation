"""Cursor pagination (C11): ``?limit=&cursor=`` -> ``{"items": [], "next_cursor": null}``.

The cursor is the id (or sort key) of the last item returned; it is opaque to clients.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Generic, TypeVar

from pydantic import BaseModel, Field

from common.errors import CADError, ErrorCode

T = TypeVar("T")
DEFAULT_LIMIT = 50
MAX_LIMIT = 200


class Page(BaseModel, Generic[T]):
    items: list[T] = Field(default_factory=list)
    next_cursor: str | None = None


def check_limit(limit: int) -> int:
    if not 1 <= limit <= MAX_LIMIT:
        raise CADError(
            ErrorCode.INVALID_PARAMETERS,
            f"limit must be between 1 and {MAX_LIMIT}.",
            details={"field": "limit"},
        )
    return limit


def paginate(
    items: Sequence[T], key: Callable[[T], str], limit: int, cursor: str | None
) -> Page[T]:
    """Page over ``items`` already sorted by ``key`` (ascending, unique)."""
    check_limit(limit)
    rows = [i for i in items if cursor is None or key(i) > cursor]
    window = rows[:limit]
    more = len(rows) > limit
    return Page[T](
        items=list(window), next_cursor=key(window[-1]) if more and window else None
    )
