"""``/api/v1`` (F12, CONTRACTS C11). One router per resource; routes call services only."""

from fastapi import APIRouter

from backend.app.api.v1 import documents, jobs, projects, requests, system, ws

router = APIRouter(prefix="/api/v1")
for module in (system, projects, documents, requests, jobs, ws):
    router.include_router(module.router)
