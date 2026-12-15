"""Adapter routing (F07): reject, ask, or propose; never substitute silently.

Flow: read the requested CAD -> fetch its capabilities at runtime -> compare the
required operations -> decide.

* ``selected``: the requested (or only) adapter supports every required operation.
  Operations reported ``limited`` are listed so the caller can show them.
* ``ask``: the requested adapter lacks something, or several adapters qualify and
  none was requested. ``alternatives`` lists adapters that cover everything. The
  caller must get the user's choice; this function never switches CAD itself.
* ``rejected``: nothing can do the job. ``missing_operations`` says what.

Operations are matched by name only. An unsupported operation is never replaced
by a different one, because that could change design intent.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from cad_adapters.base.models import CapabilityReport
from cad_adapters.base.registry import AdapterRegistry
from common.errors import CADError, ErrorCode


class RoutingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requested_cad: str | None = None  # adapter id the user asked for
    required_operations: list[str] = Field(default_factory=list)


class Alternative(BaseModel):
    adapter_id: str
    limited_operations: list[str] = Field(default_factory=list)


class RoutingDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["selected", "ask", "rejected"]
    adapter_id: str | None = None
    error_code: ErrorCode | None = None
    message: str
    missing_operations: list[str] = Field(default_factory=list)
    limited_operations: list[str] = Field(default_factory=list)
    alternatives: list[Alternative] = Field(default_factory=list)


def _report(registry: AdapterRegistry, adapter_id: str) -> CapabilityReport | CADError:
    try:
        envelope = registry.get(adapter_id).get_capabilities()
    except CADError as exc:
        return exc
    if not envelope.ok or envelope.data is None:
        code = envelope.error.code if envelope.error else ErrorCode.INTERNAL_ERROR
        message = (
            envelope.error.message if envelope.error else "Capabilities unavailable."
        )
        return CADError(ErrorCode(code), message)
    return envelope.data


def _compare(
    report: CapabilityReport, required: list[str]
) -> tuple[list[str], list[str]]:
    missing = [op for op in required if not report.supports(op)]
    limited = [op for op in required if report.operations.get(op) == "limited"]
    return missing, limited


def select_adapter(
    request: RoutingRequest, registry: AdapterRegistry
) -> RoutingDecision:
    """Choose an adapter for the required operations. See the module docstring."""
    required = list(dict.fromkeys(request.required_operations))
    reports: dict[str, CapabilityReport] = {}
    failures: dict[str, CADError] = {}
    for adapter_id in registry.discover():
        if (
            getattr(registry.get(adapter_id), "simulated", False)
            and adapter_id != request.requested_cad
        ):
            continue  # test doubles are never proposed as alternatives
        result = _report(registry, adapter_id)
        if isinstance(result, CADError):
            failures[adapter_id] = result
        else:
            reports[adapter_id] = result

    def covering(exclude: str | None) -> list[Alternative]:
        found = []
        for adapter_id, rep in reports.items():
            if adapter_id == exclude:
                continue
            missing, limited = _compare(rep, required)
            if not missing:
                found.append(
                    Alternative(adapter_id=adapter_id, limited_operations=limited)
                )
        return found

    if request.requested_cad is not None:
        wanted = request.requested_cad
        if wanted in failures or wanted not in reports:
            err = failures.get(wanted) or CADError(
                ErrorCode.ADAPTER_NOT_FOUND,
                f"No adapter is registered with id '{wanted}'.",
            )
            return RoutingDecision(
                decision="rejected",
                adapter_id=wanted,
                error_code=err.code,
                message=err.message,
                alternatives=covering(exclude=wanted),
            )
        missing, limited = _compare(reports[wanted], required)
        if not missing:
            return RoutingDecision(
                decision="selected",
                adapter_id=wanted,
                message=f"{wanted} supports every required operation.",
                limited_operations=limited,
            )
        alternatives = covering(exclude=wanted)
        text = f"{wanted} does not support: {', '.join(missing)}."
        if alternatives:
            names = ", ".join(a.adapter_id for a in alternatives)
            return RoutingDecision(
                decision="ask",
                adapter_id=wanted,
                error_code=ErrorCode.CAPABILITY_UNSUPPORTED,
                message=f"{text} {names} could do it; confirm before switching CAD.",
                missing_operations=missing,
                alternatives=alternatives,
            )
        return RoutingDecision(
            decision="rejected",
            adapter_id=wanted,
            error_code=ErrorCode.CAPABILITY_UNSUPPORTED,
            message=text,
            missing_operations=missing,
        )

    candidates = covering(exclude=None)
    if len(candidates) == 1:
        only = candidates[0]
        return RoutingDecision(
            decision="selected",
            adapter_id=only.adapter_id,
            message=f"{only.adapter_id} is the only adapter that supports every required operation.",
            limited_operations=only.limited_operations,
        )
    if candidates:
        return RoutingDecision(
            decision="ask",
            message="Several adapters qualify; ask which CAD to use.",
            alternatives=candidates,
        )
    missing = sorted(
        {op for rep in reports.values() for op in _compare(rep, required)[0]}
        if reports
        else set(required)
    )
    return RoutingDecision(
        decision="rejected",
        error_code=ErrorCode.CAPABILITY_UNSUPPORTED
        if reports
        else ErrorCode.ADAPTER_NOT_FOUND,
        message="No registered adapter supports every required operation."
        if reports
        else "No adapter is registered.",
        missing_operations=missing,
    )
