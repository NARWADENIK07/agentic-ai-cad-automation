"""F27 batch rules without a database or CAD."""

from __future__ import annotations

import pytest

from automation_engine.batches import (
    MAX_ITEMS,
    batch_hash,
    check_item_count,
    counts,
    document_names,
    final_status,
)
from common.errors import CADError, ErrorCode


def test_the_batch_hash_covers_every_plan_and_option() -> None:
    base = batch_hash(
        "w" * 64, ["a", "b"], stop_on_first_failure=False, adapter_id="mock"
    )
    assert base == batch_hash(
        "w" * 64, ["a", "b"], stop_on_first_failure=False, adapter_id="mock"
    )
    assert (
        len(
            {
                base,
                batch_hash(
                    "x" * 64, ["a", "b"], stop_on_first_failure=False, adapter_id="mock"
                ),
                batch_hash(
                    "w" * 64, ["a", "c"], stop_on_first_failure=False, adapter_id="mock"
                ),
                batch_hash(
                    "w" * 64, ["b", "a"], stop_on_first_failure=False, adapter_id="mock"
                ),
                batch_hash(
                    "w" * 64, ["a", "b"], stop_on_first_failure=True, adapter_id="mock"
                ),
                batch_hash(
                    "w" * 64,
                    ["a", "b"],
                    stop_on_first_failure=False,
                    adapter_id="freecad",
                ),
            }
        )
        == 6
    )


@pytest.mark.parametrize(
    "statuses,cancelled,expected",
    [
        (["completed"] * 3, False, "completed"),
        (["completed", "failed", "completed"], False, "completed_with_errors"),
        (["completed", "failed", "skipped"], False, "completed_with_errors"),
        (["failed", "failed"], False, "failed"),
        (["failed", "skipped"], False, "failed"),
        (["completed", "cancelled", "cancelled"], True, "cancelled"),
        ([], False, "failed"),
    ],
)
def test_final_status(statuses: list[str], cancelled: bool, expected: str) -> None:
    assert final_status(statuses, cancelled=cancelled) == expected


def test_counts_name_every_status() -> None:
    assert counts(["completed", "failed", "completed"]) == {
        "queued": 0,
        "running": 0,
        "completed": 2,
        "failed": 1,
        "cancelled": 0,
        "skipped": 0,
    }


def test_document_names_are_unique_and_valid() -> None:
    assert document_names("plate", [None, "special", None]) == [
        "plate_001",
        "special",
        "plate_003",
    ]
    for bad in (["a", "a"], ["../x"], ["x" * 81], ["has space"]):
        with pytest.raises(CADError) as exc:
            document_names("p", bad)
        assert (
            exc.value.code is ErrorCode.INVALID_PARAMETERS
            and "item_index" in exc.value.details
        )


def test_item_count_limits() -> None:
    check_item_count(1)
    check_item_count(MAX_ITEMS)
    for n in (0, MAX_ITEMS + 1):
        with pytest.raises(CADError):
            check_item_count(n)
