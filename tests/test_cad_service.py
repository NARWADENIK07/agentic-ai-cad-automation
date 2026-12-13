import pytest

from cad_engine.service.cad_service import (
    CADService,
    CADServiceError,
)


class FakeCreationRegistry:
    def __init__(self):
        self.last_payload = None
        self.last_executor = None
        self.last_output_name = None

    def execute(self, payload, executor=None, output_name=None):
        self.last_payload = payload
        self.last_executor = executor
        self.last_output_name = output_name
        return {"success": True, "operation": "create_box"}

    def list_operations(self):
        return ["create_box", "create_cylinder"]


class FakeDocumentRegistry:
    def __init__(self):
        self.last_action = None
        self.last_document_path = None
        self.last_operation = None

    def execute(self, action_name, document_path, operation=None):
        self.last_action = action_name
        self.last_document_path = document_path
        self.last_operation = operation
        return {"success": True, "operation": action_name}

    def list_actions(self):
        return ["append_pad", "append_pocket", "inspect_document"]


class FakeDocumentManager:
    def __init__(self):
        self.documents = [
            {
                "name": "box",
                "filename": "box.FCStd",
                "format": "FCSTD",
                "size_bytes": 1024,
                "modified_at": "2026-12-13T10:00:00+05:30",
            }
        ]

    def list_documents(self):
        return self.documents


@pytest.fixture
def registries():
    creation = FakeCreationRegistry()
    documents = FakeDocumentRegistry()
    document_manager = FakeDocumentManager()

    service = CADService(
        creation_registry=creation,
        document_registry=documents,
        document_manager=document_manager,
    )
    return service, creation, documents, document_manager


def test_create_model(registries):
    service, creation, _, _ = registries
    payload = {
        "operation": "create_box",
        "parameters": {"name": "TestBox"},
    }

    result = service.create_model(payload, output_name="test_box.FCStd")

    assert result["success"] is True
    assert creation.last_payload == payload
    assert creation.last_output_name == "test_box.FCStd"


def test_inspect_document(registries):
    service, _, documents, _ = registries
    result = service.inspect_document("output/test.FCStd")

    assert result["success"] is True
    assert documents.last_action == "inspect_document"


def test_append_pad(registries):
    service, _, documents, _ = registries
    operation = {"operation": "append_pad", "parameters": {}}

    result = service.append_pad("output/test.FCStd", operation)

    assert result["success"] is True
    assert documents.last_action == "append_pad"
    assert documents.last_operation == operation


def test_append_pocket(registries):
    service, _, documents, _ = registries
    operation = {"operation": "create_pocket", "parameters": {}}

    result = service.append_pocket("output/test.FCStd", operation)

    assert result["success"] is True
    assert documents.last_action == "append_pocket"
    assert documents.last_operation == operation


def test_list_operations(registries):
    service, _, _, _ = registries
    assert service.list_operations() == ["create_box", "create_cylinder"]


def test_list_document_actions(registries):
    service, _, _, _ = registries
    assert service.list_document_actions() == [
        "append_pad",
        "append_pocket",
        "inspect_document",
    ]


def test_list_documents(registries):
    service, _, _, document_manager = registries
    result = service.list_documents()

    assert result == document_manager.documents
    assert result[0]["filename"] == "box.FCStd"


def test_list_documents_failure_is_wrapped(registries):
    service, _, _, document_manager = registries

    def failing_list_documents():
        raise OSError("Output directory cannot be accessed")

    document_manager.list_documents = failing_list_documents

    with pytest.raises(
        CADServiceError,
        match="Failed to list CAD documents",
    ):
        service.list_documents()


def test_creation_failure_is_wrapped(registries):
    service, creation, _, _ = registries

    def failing_execute(**kwargs):
        raise ValueError("Invalid CAD request")

    creation.execute = failing_execute

    with pytest.raises(
        CADServiceError,
        match="Failed to create CAD model",
    ):
        service.create_model({"operation": "invalid"})


def test_document_action_failure_is_wrapped(registries):
    service, _, documents, _ = registries

    def failing_execute(**kwargs):
        raise ValueError("Document not found")

    documents.execute = failing_execute

    with pytest.raises(
        CADServiceError,
        match="Failed to execute",
    ):
        service.inspect_document("missing.FCStd")
