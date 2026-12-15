"""Conformance suite for the Onshape adapter against a SYNTHETIC Onshape server (F28).

The server (``onshape_fake.py``) is hand-written from the public docs, not recorded from the
live service. A pass proves the adapter's logic and request building only.
"""

import pytest
from conformance import BOX, AdapterConformance, Harness
from onshape_fake import ACCESS, SECRET, FakeOnshape

from cad_adapters.base.models import AdapterConfig, OperationRequest
from cad_adapters.onshape import OnshapeAdapter
from cad_adapters.onshape.client import Credentials, OnshapeClient


def make(fake: FakeOnshape) -> OnshapeAdapter:
    creds = Credentials(ACCESS, SECRET)
    return OnshapeAdapter(
        client_factory=lambda c, t: OnshapeClient(
            c, transport=fake.transport(), timeout_seconds=t, sleep=lambda s: None
        ),
        credentials=creds,
        sleep=lambda s: None,
    )


class TestOnshapeConformance(AdapterConformance):
    @pytest.fixture
    def harness(self, tmp_path) -> Harness:
        fake = FakeOnshape()

        def timeout_case():
            fake.timeout_next = True
            return make(fake), OperationRequest(operation="create_box", params=BOX)

        return Harness(
            make_adapter=lambda: make(fake),
            config=AdapterConfig(workspace_root=str(tmp_path / "ws")),
            make_timeout_case=timeout_case,
        )
