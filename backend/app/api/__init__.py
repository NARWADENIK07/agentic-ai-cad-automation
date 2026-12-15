"""Backend API package. ``app`` is the ASGI application; ``legacy`` keeps the pre-F12 routes."""

from backend.app.api.app import create_app
from backend.app.api.legacy import cad_service

app = create_app()

__all__ = ["app", "cad_service", "create_app"]
