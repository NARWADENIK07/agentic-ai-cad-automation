"""``/api/v1`` (F12, CONTRACTS C11). One router per resource; routes call services only.

F14: every router except `auth` and the public `/health` is guarded by ``get_current_actor`` here, so a new
route cannot forget authentication; services still check the role for the action (``ProjectService.scope``).
"""

from fastapi import APIRouter

from backend.app.api.deps import Authenticated
from backend.app.api.v1 import (
    assistants,
    audit,
    auth,
    batches,
    bridge,
    changes,
    documents,
    drawing_sheets,
    drawings,
    jobs,
    knowledge,
    model_settings,
    organization,
    projects,
    requests,
    system,
    workflows,
    ws,
)

router = APIRouter(prefix="/api/v1")
router.include_router(system.public)
router.include_router(auth.router)
router.include_router(bridge.public)  # the pairing code is the credential; rate limited
router.include_router(bridge.sockets)  # authenticates itself with its first frame
router.include_router(
    ws.router
)  # authenticates itself (a WebSocket cannot answer 401 before it is accepted)
for module in (
    system,
    projects,
    documents,
    drawing_sheets,
    drawings,
    requests,
    jobs,
    audit,
    organization,
    bridge,
    assistants,
    changes,
    knowledge,
    model_settings,
    workflows,
    batches,
):
    router.include_router(module.router, dependencies=Authenticated)
router.include_router(workflows.runs_router, dependencies=Authenticated)
