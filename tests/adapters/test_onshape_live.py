"""Live Onshape test (F28). Needs ONSHAPE_ACCESS_KEY and ONSHAPE_SECRET_KEY; never run by default.

    python -m pytest -m onshape

It creates real documents in the account and spends API calls from the annual quota. It is the only test
that can show Onshape accepts the requests the adapter builds. NOT RUN in F28 (no account on the build machine).
"""

import pytest
from conformance import BOX

from cad_adapters.base.models import (
    AdapterConfig,
    DocumentRef,
    ExportRequest,
    OperationRequest,
)
from cad_adapters.onshape import OnshapeAdapter
from cad_adapters.onshape.client import credentials_from_environment

pytestmark = pytest.mark.onshape


@pytest.mark.skipif(
    credentials_from_environment() is None,
    reason="needs Onshape credentials in the environment",
)
def test_box_inspect_and_step_export_on_a_real_account(tmp_path):
    adapter = OnshapeAdapter()
    assert adapter.connect(
        AdapterConfig(workspace_root=str(tmp_path), timeout_seconds=60)
    ).ok
    made = adapter.execute_operation(
        OperationRequest(operation="create_box", params=BOX, target_name="f28_live_box")
    )
    assert made.ok, made.error
    inspected = adapter.inspect_document(DocumentRef(name="f28_live_box"))
    assert inspected.ok and inspected.data["volume_mm3"] == pytest.approx(
        40 * 30 * 10, rel=1e-3
    )
    exported = adapter.export_document(
        ExportRequest(document=DocumentRef(name="f28_live_box"), target_format="STEP")
    )
    assert exported.ok, exported.error
