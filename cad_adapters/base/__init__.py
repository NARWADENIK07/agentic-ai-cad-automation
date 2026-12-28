"""Adapter contract: protocol, models, registry, routing (CONTRACTS C7, C8)."""

from cad_adapters.base.adapter import (
    BatchExecutor,
    CADAdapter,
    DocumentImporter,
    GeometryImporter,
    batch_executor,
)
from cad_adapters.base.models import (
    AdapterConfig,
    CapabilityReport,
    DocumentRef,
    ExportRequest,
    OperationRequest,
    Support,
)
from cad_adapters.base.registry import AdapterRegistry
from cad_adapters.base.routing import RoutingDecision, RoutingRequest, select_adapter

__all__ = [
    "AdapterConfig",
    "AdapterRegistry",
    "BatchExecutor",
    "CADAdapter",
    "CapabilityReport",
    "DocumentImporter",
    "DocumentRef",
    "ExportRequest",
    "GeometryImporter",
    "OperationRequest",
    "RoutingDecision",
    "RoutingRequest",
    "Support",
    "batch_executor",
    "select_adapter",
]
