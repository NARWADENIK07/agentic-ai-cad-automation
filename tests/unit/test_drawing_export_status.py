"""F33 Step 4, change d (CONTRACTS C13 and C14): only ``fail`` refuses a drawing export."""

from __future__ import annotations

import pytest

from cad_adapters.base import DocumentRef, OperationRequest
from cad_adapters.mock import drawing as mock_drawing
from common.errors import ErrorCode
from tests.unit.test_drawing_build import (
    _adapter,
    _plate,
    build_drawing,
    flagship_spec,
    ungrouped,
)
from tests.unit.test_drawing_build import source  # noqa: F401


@pytest.mark.parametrize("fmt", ["SVG", "PDF"])
@pytest.mark.parametrize("status", ["pass", "warn", "fail"])
def test_export_is_refused_only_on_fail(source, monkeypatch, status, fmt) -> None:  # noqa: F811
    # Ungrouped, with holes listed along X: two equal position labels overlap, which is a real warning.
    ungrouped(monkeypatch)
    order = (0, 2, 1, 3) if status == "pass" else (0, 1, 2, 3)
    adapter = _adapter(_plate(order=order))
    drawing = build_drawing(flagship_spec(source), adapter, source).document
    if status == "fail":
        # A failed check next to the warning: the failure decides.
        broken = [{"id": "broken", "status": "fail"}]
        monkeypatch.setattr(mock_drawing, "vector_checks", lambda *_: broken)
        monkeypatch.setattr(mock_drawing, "sheet_checks", lambda *_: broken)
    out = adapter.execute_operation(
        OperationRequest(
            operation="export_drawing",
            params={"format": fmt, "name": "again"},
            source=DocumentRef(name=drawing),
        )
    )
    if status == "fail":
        assert not out.ok and out.data is None
        assert out.error.code == ErrorCode.GEOMETRY_VALIDATION_FAILED
        assert out.error.details["validation"]["status"] == "fail"
        return
    assert out.ok, out.error
    assert out.data["validation"]["status"] == status
    assert out.data["sha256"] and out.data["size_bytes"] > 0
    warned = [c["id"] for c in out.data["validation"]["checks"] if c["status"] == "warn"]  # fmt: skip
    assert warned == ([] if status == "pass" else ["dimension_labels_clear"])
