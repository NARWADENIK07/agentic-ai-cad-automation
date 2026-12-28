"""``pytest --runtime-protocol 1|2``: the whole suite without batching, or with it everywhere (F37, D-088).

Without the option the tests run the product as it is: chains are batched, a single call is protocol v1.
``1``: every step gets a process of its own, as before F37. ``2``: also a single call of an operation that can be batched
goes as protocol v2. Exports, inspection, primitives and assemblies have no v2 form and stay v1.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from cad_engine.executor import batch
from cad_engine.executor.batch import BatchCall, _Group, _Ready
from cad_engine.executor.primitives import PrimitiveExecutor
from cad_engine.executor.protocol import BATCH_OPERATIONS

_run, _group = PrimitiveExecutor._run, batch._group
counted = {
    "v1": 0,
    "v2": 0,
}  # calls and steps that went each way, for the last line of the run


def _count_run(self, op_id, operation, params, document_path, diag, source_path=None):  # noqa: ANN001, ANN202
    counted["v1"] += 1
    return _run(self, op_id, operation, params, document_path, diag, source_path)


def _run_as_v2(self, op_id, operation, params, document_path, diag, source_path=None):  # noqa: ANN001, ANN202
    if operation not in BATCH_OPERATIONS:
        return _count_run(self, op_id, operation, params, document_path, diag, source_path)  # fmt: skip
    call = BatchCall(operation, params, op_id)
    step = _Ready(0, op_id, call, params, document_path, source_path, "")
    out: list[Any] = []
    _Group(self, [step], lambda _, envelope: out.append(envelope)).run()
    return out[0]


_group_run = _Group.run


def _count_group_run(self) -> None:  # noqa: ANN001
    counted["v2"] += len(self.steps)
    _group_run(self)


def use(protocol: str | None) -> None:
    """Change this process for the whole run. ``None``: the product."""
    PrimitiveExecutor._run = _run_as_v2 if protocol == "2" else _count_run  # type: ignore[method-assign]
    batch._group = (lambda *_: []) if protocol == "1" else _group
    _Group.run = _count_group_run  # type: ignore[method-assign]


@contextmanager
def product() -> Iterator[None]:
    """The product as it is, whatever the option says: for tests that are about batching itself."""
    before = PrimitiveExecutor._run, batch._group
    PrimitiveExecutor._run, batch._group = _count_run, _group  # type: ignore[method-assign]
    try:
        yield
    finally:
        PrimitiveExecutor._run, batch._group = before  # type: ignore[method-assign]
