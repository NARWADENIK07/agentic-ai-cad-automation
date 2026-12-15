"""Backend for the web UI end-to-end tests (F16): the real API app, a MockAdapter and a scripted model.

Run: ``python tests/e2e/web_backend.py --port 8765`` (Playwright starts it, see ``apps/web/playwright.config.ts``).

- Database and workspace are a fresh temporary folder; nothing is written outside it.
- Authentication is the real one (mode ``required``, open registration): the tests register a user.
- The model is a ``FakeProvider`` that answers the flagship request, exactly as in ``tests/api``. A fresh provider is
  built for every graph run, so any number of requests work. Every request is read as the flagship plate.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import uvicorn  # noqa: E402

from backend.app.api import create_app  # noqa: E402
from backend.app.auth.service import AuthSettings  # noqa: E402
from backend.app.core.runtime import ApiRuntime  # noqa: E402
from backend.app.database import make_engine, make_session_factory  # noqa: E402
from backend.app.database.migrate import upgrade  # noqa: E402
from cad_adapters.base import AdapterRegistry  # noqa: E402
from cad_adapters.mock import MockAdapter  # noqa: E402
from llm_gateway import FakeProvider, LLMGateway  # noqa: E402


def _field(field: str, value: Any, unit: str | None, span: str) -> dict[str, Any]:
    return {"field": field, "value": value, "unit": unit, "source_span": span}


def flagship_script() -> list[dict[str, Any]]:
    return [
        {"intent": "create_mounting_plate", "confidence": 0.9, "reason": "e2e"},
        {"fields": [
            _field("plate_length", 120, "mm", "120 × 80 × 10 mm"), _field("plate_width", 80, "mm", "80 × 10 mm"),
            _field("plate_thickness", 10, "mm", "10 mm"), _field("hole_count", 4, None, "four"),
            _field("hole_diameter", 8, "mm", "8 mm holes"),
        ]},
    ]


def build_runtime(folder: Path) -> ApiRuntime:
    url = f"sqlite:///{(folder / 'e2e.sqlite3').as_posix()}"
    upgrade(url)
    registry = AdapterRegistry()
    registry.register_instance(MockAdapter())
    return ApiRuntime(
        session_factory=make_session_factory(make_engine(url)), workspace=folder / "ws", adapters=registry,
        gateway_factory=lambda: LLMGateway(FakeProvider(flagship_script())),
        default_adapter="mock", event_poll_seconds=0.05,
        auth_settings=AuthSettings(secret="e" * 48, rate_limit=1000),
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    folder = Path(tempfile.mkdtemp(prefix="cadstudio_e2e_"))
    app = create_app(build_runtime(folder))
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
