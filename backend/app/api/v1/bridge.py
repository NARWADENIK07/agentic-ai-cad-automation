"""Local CAD bridge routes (F19, ADR D-030, CONTRACTS C16).

* ``POST /bridge/pairings``: the signed-in user gets a one-time code (10 min) to type into the bridge.
* ``POST /bridge/pair``: public, rate limited. The bridge swaps the code for a device secret (30 days, shown once).
* ``GET /bridge/devices``, ``DELETE /bridge/devices/{id}`` (revoke), ``GET /bridge/sessions``: the caller's own devices only.
* ``WS /bridge/connect``: the bridge dials in; it authenticates with its first frame (never the URL). See ``common/bridge_protocol.py``.

Pairing and devices belong to a user, not a project; using a bridge in a project goes through the normal
``request.create`` gate. Nobody sees another user's devices.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Request, Response, WebSocket
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field

from backend.app.api.deps import Actor, Runtime, client_host

router = APIRouter(prefix="/bridge", tags=["Bridge"])
public = APIRouter(
    prefix="/bridge", tags=["Bridge"]
)  # pair only: the code is the credential
sockets = APIRouter(
    prefix="/bridge", tags=["Bridge"]
)  # authenticates itself with the first frame


class PairBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: Annotated[str, Field(min_length=8, max_length=16)]
    name: Annotated[str, Field(min_length=1, max_length=80)]
    platform: Annotated[str, Field(max_length=40)] = ""


@router.post("/pairings", status_code=201)
def create_pairing(
    actor: Actor, runtime: Runtime, request: Request, response: Response
) -> dict[str, Any]:
    """A one-time pairing code, valid 10 minutes. Shown once; type it into `python -m cad_bridge pair`."""
    response.headers["Cache-Control"] = "no-store"
    return runtime.bridge().service.create_pairing(actor, client_host(request))


@public.post("/pair", status_code=201)
def pair(
    body: PairBody, runtime: Runtime, request: Request, response: Response
) -> dict[str, Any]:
    """Exchange a pairing code for the device secret. The code works once; the secret is shown once."""
    response.headers["Cache-Control"] = "no-store"
    return runtime.bridge().service.pair(
        body.code, body.name, body.platform, client_host(request)
    )


@router.get("/devices")
def list_devices(actor: Actor, runtime: Runtime) -> dict[str, Any]:
    """Your paired computers: status `online`, `offline`, `revoked` or `expired`."""
    hub = runtime.bridge()
    return {
        "items": hub.service.list_devices(actor, hub.online_devices(actor)),
        "next_cursor": None,
    }


@router.delete("/devices/{device_id}", status_code=204)
async def revoke_device(device_id: str, actor: Actor, runtime: Runtime) -> Response:
    """Revoke a device: its secret stops working and a live connection is closed (code 4401)."""
    hub = runtime.bridge()
    await run_in_threadpool(hub.service.revoke, actor, device_id)
    await hub.revoke(device_id)
    return Response(status_code=204)


@router.get("/sessions")
def list_sessions(actor: Actor, runtime: Runtime) -> dict[str, Any]:
    """Your recent bridge connections."""
    return {"items": runtime.bridge().service.list_sessions(actor), "next_cursor": None}


@sockets.websocket("/connect")
async def connect(websocket: WebSocket, runtime: Runtime) -> None:
    await runtime.bridge().serve(websocket)
