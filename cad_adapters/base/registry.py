"""AdapterRegistry: register adapter factories, discover them, get one by id."""

from __future__ import annotations

from collections.abc import Callable

from cad_adapters.base.adapter import CADAdapter
from common.errors import CADError, ErrorCode

AdapterFactory = Callable[[], CADAdapter]


class AdapterRegistry:
    """Maps adapter id -> factory. Factories run lazily and instances are cached."""

    def __init__(self) -> None:
        self._factories: dict[str, AdapterFactory] = {}
        self._instances: dict[str, CADAdapter] = {}

    def register(
        self, adapter_id: str, factory: AdapterFactory, *, replace: bool = False
    ) -> None:
        if adapter_id in self._factories and not replace:
            raise CADError(
                ErrorCode.CONFLICT, f"Adapter '{adapter_id}' is already registered."
            )
        self._factories[adapter_id] = factory
        self._instances.pop(adapter_id, None)

    def register_instance(self, adapter: CADAdapter, *, replace: bool = False) -> None:
        self.register(adapter.adapter_id, lambda: adapter, replace=replace)

    def discover(self) -> list[str]:
        """Registered adapter ids, sorted."""
        return sorted(self._factories)

    def create(self, adapter_id: str) -> CADAdapter:
        """A new, unconnected adapter that ``get`` does not hand out (an instance registered as such is shared)."""
        self.get(adapter_id)  # the same refusal for an unknown id
        return self._factories[adapter_id]()

    def get(self, adapter_id: str) -> CADAdapter:
        if adapter_id not in self._factories:
            raise CADError(
                ErrorCode.ADAPTER_NOT_FOUND,
                f"No adapter is registered with id '{adapter_id}'.",
                details={"available": self.discover()},
            )
        if adapter_id not in self._instances:
            self._instances[adapter_id] = self._factories[adapter_id]()
        return self._instances[adapter_id]
