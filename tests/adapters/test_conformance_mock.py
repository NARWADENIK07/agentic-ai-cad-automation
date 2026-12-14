"""Conformance suite for MockAdapter (no CAD needed)."""

import pytest
from conformance import BOX, AdapterConformance, Harness

from cad_adapters.base.models import AdapterConfig, OperationRequest
from cad_adapters.mock import MockAdapter


class TestMockConformance(AdapterConformance):
    @pytest.fixture
    def harness(self) -> Harness:
        def timeout_case():
            mock = MockAdapter()
            mock.inject_timeout("create_box")
            return mock, OperationRequest(operation="create_box", params=BOX)

        return Harness(
            make_adapter=MockAdapter,
            config=AdapterConfig(workspace_root="memory"),
            make_timeout_case=timeout_case,
        )
