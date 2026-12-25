"""Health, diagnostics and adapters (F12)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from fastapi.concurrency import run_in_threadpool

from backend.app.api.deps import Actor, Organization, Runtime
from backend.app.core.runtime import BUILTIN_ADAPTERS
from cad_adapters.freecad_live.client import LiveWindow, live_enabled
from cad_adapters.onshape.client import credentials_from_environment
from common.errors import CADError
from common.version import app_version

router = APIRouter()
public = APIRouter()  # no authentication: liveness only


@public.get("/health", tags=["System"])
def health() -> dict[str, str]:
    """Liveness: the API process answers."""
    return {"status": "ok", "service": "agentic-ai-cad-automation", "api_version": "v1"}


def _model_info(runtime: Runtime) -> dict[str, Any] | None:
    """Which model answers (F16: the composer shows Local or Cloud). No endpoint, no key; ``None`` if unconfigured."""
    try:
        info = runtime.gateway_factory().provider.info
    except Exception:  # noqa: BLE001 - diagnostics must not fail because the model is not configured
        return None
    return {"id": info.model_id, "is_local": info.is_local}


@router.get("/diagnostics", tags=["System"])
def diagnostics(runtime: Runtime) -> dict[str, Any]:
    """Readiness: database reachable, adapters registered. No paths, no secrets."""
    runtime.ping_database()
    return {
        "status": "ok",
        "version": app_version(),
        "database": "ok",
        "adapters": runtime.adapters.discover(),
        "default_adapter": runtime.default_adapter,
        "max_upload_bytes": runtime.max_upload_bytes,
        "model": _model_info(runtime),
    }


def _live_status() -> dict[str, Any]:
    """F57: is the live view switched on for this server, is a FreeCAD window with the add-on running, and if not, why."""
    available, reason = LiveWindow().status()
    return {
        "enabled": live_enabled(),
        "available": available,
        **({"reason": reason} if reason else {}),
    }


@router.get("/adapters", tags=["Adapters"])
def list_adapters(runtime: Runtime, actor: Actor) -> dict[str, Any]:
    """Registered CAD adapters, plus `bridge` (F19): the CAD on your own computer, `available` while one of your bridges is online.
    Capabilities are detected on demand, see the next route."""
    items = [
        {
            "id": i,
            "default": i == runtime.default_adapter,
            "known": i in BUILTIN_ADAPTERS,
            **(
                {"available": credentials_from_environment() is not None}
                if i == "onshape"
                else {}
            ),
            **(_live_status() if i == "freecad_live" else {}),
        }
        for i in runtime.adapters.discover()
    ]  # F28: onshape is available only with credentials in the environment
    items.append(
        {
            "id": "bridge",
            "default": False,
            "known": False,
            "available": bool(runtime.bridge().online_devices(actor)),
        }
    )
    return {"items": items, "next_cursor": None}


@router.get("/adapters/{adapter_id}/capabilities", tags=["Adapters"])
def adapter_capabilities(
    adapter_id: str, runtime: Runtime, actor: Actor
) -> dict[str, Any]:
    """The adapter's C8 capability report, probed at runtime (connects the adapter on first use).
    `bridge` asks your own online bridge (F19)."""
    adapter = (
        runtime.bridge_adapter(actor, "probe", adapter_id)
        if runtime.is_bridge(adapter_id)
        else runtime.adapter(adapter_id)
    )
    result = adapter.get_capabilities()
    if not result.ok or result.data is None:
        raise CADError(
            result.error.code, result.error.message, retryable=result.error.retryable
        )  # type: ignore[union-attr]
    return result.data.model_dump(mode="json")


_CHECK_KEYS = (
    "id",
    "name",
    "status",
    "required",
    "version",
    "bundled_python_version",
    "executable",
    "message",
)


def _doctor_report() -> dict[str, Any]:
    from scripts.doctor import (
        build_report,
    )  # the same checks as `python scripts/doctor.py`

    report = build_report()
    return {
        "status": report["status"],
        "failed_checks": report["failed_checks"],
        "warning_checks": report["warning_checks"],
        "checks": [{k: c[k] for k in _CHECK_KEYS if k in c} for c in report["checks"]],
    }


@router.get("/diagnostics/environment", tags=["System"])
async def environment(organization: Organization) -> dict[str, Any]:
    """Doctor results (FreeCAD, Python, packages). Admin and owner only: it names local paths."""
    organization.require_admin()
    return await run_in_threadpool(_doctor_report)
