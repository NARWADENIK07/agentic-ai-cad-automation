"""``python -m mcp_server``: MCP over stdio. stdout belongs to the protocol; messages for people go to stderr."""

from __future__ import annotations

import os
import sys

import anyio

from mcp_server.api import Api, ApiError
from mcp_server.server import build_server
from mcp_server.settings import Settings, SetupError, load


async def _first_check(settings: Settings) -> None:
    """A client of its own: connections belong to the event loop that opened them."""
    api = Api(settings)
    try:
        await api.check()
    except ApiError as exc:  # not running yet: every tool call checks again first
        print(f"cad-studio: {exc.message}", file=sys.stderr)
    finally:
        await api.aclose()


def main() -> int:
    try:
        settings = load(os.environ)
        anyio.run(_first_check, settings)
    except SetupError as exc:
        print(f"cad-studio: {exc}", file=sys.stderr)
        return 2
    build_server(Api(settings)).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
