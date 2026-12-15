"""Adapter contract: protocol, models, registry, routing (CONTRACTS C7, C8)."""

from cad_adapters.base.adapter import CADAdapter, DocumentImporter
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
    "CADAdapter",
    "CapabilityReport",
    "DocumentImporter",
    "DocumentRef",
    "ExportRequest",
    "OperationRequest",
    "RoutingDecision",
    "RoutingRequest",
    "Support",
    "select_adapter",
]
