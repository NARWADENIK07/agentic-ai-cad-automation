"""Command line of the local CAD bridge (F19).

python -m cad_bridge pair --server https://cad.example.com --code ABCD-EFGH --name "Office PC"
python -m cad_bridge run [--adapter freecad|mock] [--workspace DIR] [--status-port N]
python -m cad_bridge status
python -m cad_bridge unpair
"""

from __future__ import annotations

import argparse
import asyncio
import importlib
import platform
import signal
import sys
from datetime import datetime
from pathlib import Path

import httpx

from cad_bridge import __version__
from cad_bridge import credentials as store
from cad_bridge.client import BridgeClient, Fatal
from cad_bridge.executor import BridgeExecutor
from cad_bridge.status import StatusServer
from cad_bridge.urls import InsecureServerError, pair_url
from common.logging import configure_logging

ADAPTERS = {
    "freecad": ("cad_adapters.freecad", "FreeCADAdapter"),
    "mock": ("cad_adapters.mock", "MockAdapter"),
}


def adapter_factory(name: str):  # noqa: ANN201
    module, cls = ADAPTERS[name]
    return lambda _project: getattr(importlib.import_module(module), cls)()


def pair(
    server: str,
    code: str,
    name: str,
    home: Path | None,
    transport: httpx.BaseTransport | None = None,
) -> store.Credentials:
    """Swap a pairing code for a device secret and keep it owner-only. Raises ``store.CredentialsError`` on refusal."""
    url = pair_url(server)  # refuses plain http to a non-loopback host
    with httpx.Client(timeout=15, follow_redirects=False, transport=transport) as http:
        response = http.post(
            url, json={"code": code, "name": name, "platform": platform.system()[:40]}
        )
    if response.status_code != 201:
        message = (
            "The pairing code is invalid or expired."
            if response.status_code in (401, 403)
            else f"The server refused pairing (HTTP {response.status_code})."
        )
        raise store.CredentialsError(message)
    body = response.json()
    credentials = store.Credentials(
        server.rstrip("/"), body["device_id"], body["device_secret"], body["expires_at"]
    )
    store.save(credentials, home)
    return credentials


async def run(
    credentials: store.Credentials,
    adapter: str,
    workspace: Path,
    status_port: int | None,
) -> None:
    status = {
        "state": "starting",
        "device_id": credentials.device_id,
        "version": __version__,
    }
    executor = BridgeExecutor(workspace, adapter_factory(adapter))
    client = BridgeClient(credentials, executor, status=status)
    server = None
    if status_port is not None:
        server = StatusServer(status, port=status_port)
        port = await server.start()
        print(
            f"Status: http://127.0.0.1:{port}/status  token: {server.token}", flush=True
        )  # shown once, on this console only
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:  # Windows event loop
            signal.signal(sig, lambda *_: loop.call_soon_threadsafe(stop.set))
    try:
        await client.run_forever(stop)
    finally:
        if server is not None:
            await server.stop()
        executor.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cad_bridge", description="Local CAD bridge")
    parser.add_argument(
        "--home", type=Path, default=None, help="folder for the device credentials"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("pair")
    p.add_argument("--server", required=True)
    p.add_argument("--code", required=True)
    p.add_argument("--name", default=platform.node() or "My computer")
    r = sub.add_parser("run")
    r.add_argument("--adapter", choices=sorted(ADAPTERS), default="freecad")
    r.add_argument("--workspace", type=Path, default=None)
    r.add_argument(
        "--status-port",
        type=int,
        default=None,
        help="optional loopback status port (127.0.0.1 only, token required)",
    )
    sub.add_parser("status")
    sub.add_parser("unpair")
    args = parser.parse_args(argv)
    configure_logging()
    try:
        if args.command == "pair":
            creds = pair(args.server, args.code, args.name, args.home)
            print(
                f"Paired as {creds.device_id}. Secret saved in {store.credentials_path(args.home)}. Valid until {creds.expires_at}."
            )
        elif args.command == "run":
            creds = store.load(args.home)
            workspace = (
                args.workspace or (args.home or store.default_home()) / "workspace"
            )
            asyncio.run(run(creds, args.adapter, workspace, args.status_port))
        elif args.command == "status":
            creds = store.load(args.home)
            left = (
                datetime.fromisoformat(creds.expires_at)
                - datetime.now(datetime.fromisoformat(creds.expires_at).tzinfo)
            ).days
            print(
                f"Paired: {creds.device_id} with {creds.server}; secret valid for {left} more days."
            )
        else:
            print(
                "Removed the local credentials."
                if store.delete(args.home)
                else "Nothing to remove.",
                "Also revoke this computer on the server (DELETE /api/v1/bridge/devices/<id>).",
            )
    except (store.CredentialsError, InsecureServerError, Fatal) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except httpx.HTTPError:
        print("The server could not be reached.", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
