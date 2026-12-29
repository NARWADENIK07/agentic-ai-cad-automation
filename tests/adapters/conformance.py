"""Adapter conformance suite (F07). The documented way to add an adapter.

To add an adapter ``X``:

1. Write ``tests/adapters/test_conformance_x.py``::

       from conformance import AdapterConformance, Harness

       class TestXConformance(AdapterConformance):
           @pytest.fixture
           def harness(self, ...):
               return Harness(make_adapter=..., config=..., make_timeout_case=...)

   Add ``pytestmark = pytest.mark.freecad`` (or ``integration``) when it needs a CAD.
2. Run ``python -m pytest tests/adapters/test_conformance_x.py``.

A test may skip only through ``require_operation`` / ``require_format`` below, which
cites the capability the adapter itself reported. Never skip for any other reason.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pytest

from cad_adapters.base.adapter import CADAdapter
from cad_adapters.base.models import (
    SUPPORT_LEVELS,
    AdapterConfig,
    CapabilityReport,
    DocumentRef,
    ExportRequest,
    OperationRequest,
)
from common.errors import ErrorCode
from common.ids import IdPrefix, new_id
from common.results import ResultEnvelope

C5_NAMES = {
    "create_box", "create_cylinder", "create_sphere", "create_cone", "create_sketch",
    "add_pad", "add_pocket", "add_hole", "create_fillet", "create_chamfer",
    "modify_parameter", "inspect_document", "validate_document", "save_document",
    "export_document",
    # F23 (ADR D-034)
    "create_assembly", "insert_component", "place_component", "add_joint", "inspect_assembly", "check_interference",
    # F24 (ADR D-035)
    "create_drawing", "add_view", "add_dimension", "export_drawing",
    # F33 stage b (ADR D-048)
    "inspect_shape", "add_section_view", "add_detail_view",
    "add_annotation", "set_title_block",
    # F38 session 1 (ADR D-091)
    "create_datum_plane", "add_revolve", "add_groove",
    # F38 session 2 (ADR D-092)
    "add_linear_pattern", "add_polar_pattern", "add_mirror", "add_boss",
    # F38 session 3 (ADR D-095)
    "add_shell",
}  # fmt: skip


def mm(value: float) -> dict[str, Any]:
    return {"value": value, "unit": "mm"}


BOX = {"length": mm(40), "width": mm(30), "height": mm(10)}
SKETCH = {
    "sketch_id": "base_sketch",
    "plane": "XY",
    "geometry": [{"type": "rectangle", "origin": {"x": mm(0), "y": mm(0)}, "width": mm(40), "height": mm(30)}],
}  # fmt: skip


@dataclass
class Harness:
    """What the suite needs from one adapter."""

    make_adapter: Callable[[], CADAdapter]
    config: AdapterConfig
    # Returns (adapter, request) that must end in EXECUTION_TIMEOUT; None when the
    # adapter cannot time out (state the reason in ``no_timeout_reason``).
    make_timeout_case: Callable[[], tuple[CADAdapter, OperationRequest]] | None = None
    no_timeout_reason: str = ""


def check_envelope(result: ResultEnvelope[Any]) -> None:
    """C1: ok exactly when error is null; failure carries no data and a code."""
    assert result.ok == (result.error is None)
    if result.ok:
        assert result.data is not None
    else:
        assert result.data is None
        assert result.error is not None and result.error.code in {
            c.value for c in ErrorCode
        }
        assert result.error.message


def require_operation(caps: CapabilityReport, operation: str) -> None:
    level = caps.operations.get(operation, "unsupported")
    if level == "unsupported":
        pytest.skip(
            f"capability: {caps.adapter_id} reports {operation} unsupported "
            f"({caps.reasons.get(operation, 'no reason given')})"
        )


def require_format(caps: CapabilityReport) -> str:
    formats = caps.formats.get("export", [])
    if not formats:
        pytest.skip(f"capability: {caps.adapter_id} lists no export formats")
    return formats[0]


class AdapterConformance:
    """Subclass and provide the ``harness`` fixture. Every test starts disconnected."""

    @pytest.fixture
    def adapter(self, harness: Harness) -> CADAdapter:
        adapter = harness.make_adapter()
        yield adapter
        adapter.disconnect()

    @pytest.fixture
    def connected(self, adapter: CADAdapter, harness: Harness) -> CADAdapter:
        result = adapter.connect(harness.config)
        check_envelope(result)
        assert result.ok, result.error
        return adapter

    @pytest.fixture
    def caps(self, connected: CADAdapter) -> CapabilityReport:
        result = connected.get_capabilities()
        check_envelope(result)
        assert result.ok and result.data is not None
        return result.data

    def _create_box(self, adapter: CADAdapter, name: str | None = None) -> str:
        name = name or "box_" + new_id(IdPrefix.OPERATION)[3:19]
        result = adapter.execute_operation(
            OperationRequest(operation="create_box", params=BOX, target_name=name)
        )
        check_envelope(result)
        assert result.ok, result.error
        return name

    def _create_body_document(self, adapter: CADAdapter, caps: CapabilityReport) -> str:
        """A document with a PartDesign-style body; the only kind inspect_document reads."""
        require_operation(caps, "create_sketch")
        name = "body_" + new_id(IdPrefix.OPERATION)[3:19]
        result = adapter.execute_operation(
            OperationRequest(operation="create_sketch", params=SKETCH, target_name=name)
        )
        check_envelope(result)
        assert result.ok, result.error
        return name

    # ---------------------------------------------------------- lifecycle
    def test_requires_connection(self, adapter: CADAdapter) -> None:
        for result in (adapter.health_check(), adapter.get_capabilities()):
            check_envelope(result)
            assert not result.ok and result.error.code == ErrorCode.SESSION_UNAVAILABLE

    def test_connect_health_disconnect(
        self, adapter: CADAdapter, harness: Harness
    ) -> None:
        assert adapter.connect(harness.config).ok
        health = adapter.health_check()
        check_envelope(health)
        assert health.ok
        assert adapter.disconnect().ok
        assert adapter.health_check().error.code == ErrorCode.SESSION_UNAVAILABLE

    # -------------------------------------------------------- capabilities
    def test_capabilities_report_shape(
        self, connected: CADAdapter, caps: CapabilityReport
    ) -> None:
        assert caps.adapter_id == connected.adapter_id
        assert caps.adapter_version and caps.cad_version
        assert caps.operations
        assert set(caps.operations) <= C5_NAMES
        assert set(caps.operations.values()) <= set(SUPPORT_LEVELS)
        assert set(caps.formats) >= {"export", "import"}
        for op, level in caps.operations.items():
            if level in ("limited", "unsupported"):
                assert caps.reasons.get(op), f"{op} is {level} without a stated reason"

    # --------------------------------------------------------- operations
    def test_valid_operation_succeeds_with_diagnostics(
        self, connected: CADAdapter, caps: CapabilityReport
    ) -> None:
        require_operation(caps, "create_box")
        op_id = new_id(IdPrefix.OPERATION)
        result = connected.execute_operation(
            OperationRequest(
                operation="create_box",
                params=BOX,
                operation_id=op_id,
                target_name="conf_box",
            )
        )
        check_envelope(result)
        assert result.ok, result.error
        assert result.diagnostics.operation_id == op_id
        assert result.diagnostics.adapter_id == connected.adapter_id

    def test_repeated_operation_id_is_idempotent(
        self, connected: CADAdapter, caps: CapabilityReport
    ) -> None:
        require_operation(caps, "create_box")
        request = OperationRequest(
            operation="create_box", params=BOX, operation_id=new_id(IdPrefix.OPERATION),
            target_name="conf_idem",
        )  # fmt: skip
        first, second = (
            connected.execute_operation(request),
            connected.execute_operation(request),
        )
        check_envelope(second)
        assert first.ok and second.ok

    def test_unknown_operation_is_rejected(self, connected: CADAdapter) -> None:
        result = connected.execute_operation(OperationRequest(operation="make_it_nice"))
        check_envelope(result)
        assert not result.ok and result.error.code == ErrorCode.UNKNOWN_OPERATION

    def test_invalid_parameters_are_rejected_before_running(
        self, connected: CADAdapter, caps: CapabilityReport
    ) -> None:
        require_operation(caps, "create_box")
        bare = connected.execute_operation(
            OperationRequest(
                operation="create_box", params={"length": 40, "width": 30, "height": 10}
            )
        )  # a bare number has no unit
        missing = connected.execute_operation(
            OperationRequest(operation="create_box", params={})
        )
        for result in (bare, missing):
            check_envelope(result)
            assert not result.ok
            assert result.error.code in (
                ErrorCode.INVALID_PARAMETERS,
                ErrorCode.MISSING_REQUIRED_PARAMETER,
            )

    def test_unsupported_operation_fails_loudly(
        self, connected: CADAdapter, caps: CapabilityReport
    ) -> None:
        unsupported = [
            op for op, level in caps.operations.items()
            if level == "unsupported" and op not in ("save_document", "validate_document", "export_document")
        ]  # fmt: skip
        if not unsupported:
            pytest.skip(
                f"capability: {caps.adapter_id} reports every executable operation supported"
            )
        result = connected.execute_operation(
            OperationRequest(operation=unsupported[0], params={})
        )
        check_envelope(result)
        assert not result.ok
        assert result.error.code in (
            ErrorCode.CAPABILITY_UNSUPPORTED,
            ErrorCode.UNKNOWN_OPERATION,
        )

    def test_modeling_chain_sketch_then_pad(
        self, connected: CADAdapter, caps: CapabilityReport
    ) -> None:
        for op in ("create_sketch", "add_pad"):
            require_operation(caps, op)
        sketch = connected.execute_operation(
            OperationRequest(
                operation="create_sketch", params=SKETCH, target_name="conf_s1"
            )
        )
        check_envelope(sketch)
        assert sketch.ok, sketch.error
        pad = connected.execute_operation(
            OperationRequest(
                operation="add_pad",
                params={
                    "feature_id": "base_pad",
                    "sketch_id": "base_sketch",
                    "length": mm(10),
                },
                source=DocumentRef(name="conf_s1"),
                target_name="conf_s2",
            )
        )
        check_envelope(pad)
        assert pad.ok, pad.error
        inspected = connected.inspect_document(DocumentRef(name="conf_s2"))
        check_envelope(inspected)
        assert inspected.ok and len(inspected.data["features"]) >= 2

    # ------------------------------------------------- inspect and validate
    def test_inspect_existing_and_missing_document(
        self, connected: CADAdapter, caps: CapabilityReport
    ) -> None:
        require_operation(caps, "inspect_document")
        name = self._create_body_document(connected, caps)
        inspected = connected.inspect_document(DocumentRef(name=name))
        check_envelope(inspected)
        assert inspected.ok
        missing = connected.inspect_document(DocumentRef(name="does_not_exist"))
        check_envelope(missing)
        assert not missing.ok and missing.error.code == ErrorCode.DOCUMENT_NOT_FOUND

    def test_validate_document(
        self, connected: CADAdapter, caps: CapabilityReport
    ) -> None:
        require_operation(caps, "validate_document")
        name = self._create_body_document(connected, caps)
        result = connected.validate_document(DocumentRef(name=name))
        check_envelope(result)
        assert result.ok
        assert result.data["validation"]["status"] in ("pass", "warn", "fail")
        missing = connected.validate_document(DocumentRef(name="does_not_exist"))
        assert not missing.ok

    # -------------------------------------------------------------- export
    def test_export_supported_and_unsupported_format(
        self, connected: CADAdapter, caps: CapabilityReport
    ) -> None:
        fmt = require_format(caps)
        name = self._create_body_document(connected, caps)
        done = connected.export_document(
            ExportRequest(document=DocumentRef(name=name), target_format=fmt)
        )
        check_envelope(done)
        assert done.ok, done.error
        bad = connected.export_document(
            ExportRequest(document=DocumentRef(name=name), target_format="NOPE")
        )
        check_envelope(bad)
        assert not bad.ok and bad.error.code == ErrorCode.EXPORT_UNSUPPORTED

    # ------------------------------------------------------------- timeout
    def test_timeout_maps_to_retryable_execution_timeout(
        self, harness: Harness
    ) -> None:
        if harness.make_timeout_case is None:
            pytest.skip(f"capability: no timeout case ({harness.no_timeout_reason})")
        adapter, request = harness.make_timeout_case()
        try:
            assert adapter.connect(harness.config).ok
            result = adapter.execute_operation(request)
        finally:
            adapter.disconnect()
        check_envelope(result)
        assert not result.ok
        assert (
            result.error.code == ErrorCode.EXECUTION_TIMEOUT and result.error.retryable
        )
