"""Transport rules, local credentials, the loopback status port and the "no open port" guarantee (F19)."""

from __future__ import annotations

import ast
import asyncio
import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

from bridge_support import FAST, Api, Live, RunningBridge, eventually
from cad_bridge import credentials as store
from cad_bridge.cli import pair as cli_pair
from cad_bridge.client import BridgeClient
from cad_bridge.credentials import Credentials
from cad_bridge.executor import BridgeExecutor
from cad_bridge.status import StatusRefused, StatusServer
from cad_bridge.urls import InsecureServerError, http_base, pair_url, websocket_url

ROOT = Path(__file__).parents[2]


# ---- transport -----------------------------------------------------------------------------
@pytest.mark.parametrize(
    "server",
    [
        "http://cad.example.com",
        "ws://10.0.0.5:8000",
        "http://192.168.1.4",
        "ftp://x",
        "https://user:pw@cad.example.com",
        "cad.example.com",
        "",
    ],
)
def test_plain_text_to_a_remote_host_and_odd_urls_are_refused(server: str):
    with pytest.raises(InsecureServerError):
        websocket_url(server)
    with pytest.raises(InsecureServerError):
        pair_url(server)


def test_tls_is_fine_and_loopback_may_use_plain_text():
    assert (
        websocket_url("https://cad.example.com")
        == "wss://cad.example.com/api/v1/bridge/connect"
    )
    assert (
        websocket_url("https://cad.example.com/base/")
        == "wss://cad.example.com/base/api/v1/bridge/connect"
    )
    assert (
        websocket_url("wss://cad.example.com")
        == "wss://cad.example.com/api/v1/bridge/connect"
    )
    assert (
        websocket_url("http://127.0.0.1:8000")
        == "ws://127.0.0.1:8000/api/v1/bridge/connect"
    )
    assert (
        websocket_url("http://localhost:8000")
        == "ws://localhost:8000/api/v1/bridge/connect"
    )
    assert http_base("http://[::1]:8000") == "http://[::1]:8000"
    assert (
        pair_url("https://cad.example.com")
        == "https://cad.example.com/api/v1/bridge/pair"
    )


def test_the_client_and_pairing_refuse_a_plain_remote_server_before_any_network_call(
    tmp_path,
):  # noqa: ANN001
    creds = Credentials(
        "http://cad.example.com",
        "brg_x",
        "cbs_secret_secret_secret",
        "2027-01-01T00:00:00+00:00",
    )
    with pytest.raises(InsecureServerError):
        BridgeClient(creds, BridgeExecutor(tmp_path, lambda p: None))
    with pytest.raises(InsecureServerError):
        cli_pair("http://cad.example.com", "ABCD-EFGH", "PC", tmp_path)


# ---- credentials ---------------------------------------------------------------------------
def test_credentials_are_owner_only_and_never_printed(tmp_path):  # noqa: ANN001
    creds = Credentials(
        "https://cad.example.com",
        "brg_x",
        "cbs_" + "s" * 40,
        "2027-01-01T00:00:00+00:00",
    )
    path = store.save(creds, tmp_path)
    assert store.load(tmp_path) == creds
    assert "s" * 40 not in repr(creds) and "s" * 40 not in str(creds)
    if sys.platform != "win32":
        assert path.stat().st_mode & 0o777 == 0o600
        path.chmod(0o644)
        with pytest.raises(store.CredentialsError, match="other users"):
            store.load(tmp_path)
    assert store.delete(tmp_path) is True and store.delete(tmp_path) is False
    with pytest.raises(store.CredentialsError, match="not paired"):
        store.load(tmp_path)


def test_damaged_credentials_are_reported_without_their_content(tmp_path):  # noqa: ANN001
    (tmp_path / store.FILE_NAME).write_text("{not json")
    if sys.platform != "win32":
        (tmp_path / store.FILE_NAME).chmod(0o600)
    with pytest.raises(store.CredentialsError, match="damaged"):
        store.load(tmp_path)


# ---- the pair command against a real server -------------------------------------------------
@pytest.fixture
def live(tmp_path):  # noqa: ANN001, ANN201
    api = Api(tmp_path, bridge_options=dict(FAST))
    with Live(api) as server:
        yield server


def test_pair_command_stores_the_secret_and_the_bridge_connects_with_it(
    live: Live, tmp_path
):  # noqa: ANN001
    http = live.http()
    code = http.post("/bridge/pairings").json()["code"]
    home = tmp_path / "home"
    creds = cli_pair(live.base, code, "Office PC", home)
    assert store.load(home) == creds and creds.device_id.startswith("brg_")
    with pytest.raises(store.CredentialsError, match="invalid or expired"):
        cli_pair(live.base, code, "Again", tmp_path / "other")  # a code works once
    assert not (tmp_path / "other").exists()
    paired = {
        "device_id": creds.device_id,
        "device_secret": creds.device_secret,
        "expires_at": creds.expires_at,
    }
    with RunningBridge(live, paired, tmp_path / "b") as bridge:
        bridge.wait_for("connected")


def test_the_client_stops_for_good_when_the_device_is_revoked_or_unknown(
    live: Live, tmp_path
):  # noqa: ANN001
    http = live.http()
    paired = live.pair(http)
    assert http.delete(f"/bridge/devices/{paired['device_id']}").status_code == 204
    with RunningBridge(live, paired, tmp_path / "b", run_forever=True) as bridge:
        eventually(lambda: bridge.error is not None, what="fatal refusal")
        assert (
            "revoked or expired" in str(bridge.error)
            and bridge.status["state"] == "stopped"
        )


def test_a_running_bridge_that_gets_revoked_stops_reconnecting(live: Live, tmp_path):  # noqa: ANN001
    http = live.http()
    paired = live.pair(http)
    with RunningBridge(live, paired, tmp_path / "b", run_forever=True) as bridge:
        bridge.wait_for("connected")
        assert http.delete(f"/bridge/devices/{paired['device_id']}").status_code == 204
        eventually(lambda: bridge.error is not None, what="bridge to give up")
        assert "revoked" in str(bridge.error).lower()
        assert not live.api.runtime.bridge().online_devices()


def test_a_dropped_connection_is_retried_with_the_same_secret(live: Live, tmp_path):  # noqa: ANN001
    http = live.http()
    paired = live.pair(http)
    with RunningBridge(live, paired, tmp_path / "b", run_forever=True) as bridge:
        bridge.wait_for("connected")
        first = bridge.status["session_id"]
        hub = live.api.runtime.bridge()
        conn = hub._connections[paired["device_id"]]
        asyncio.run_coroutine_threadsafe(
            conn.websocket.close(code=1012), conn.loop
        ).result(5)  # the server restarts, say
        eventually(
            lambda: (
                bridge.status.get("state") == "connected"
                and bridge.status.get("session_id") != first
            ),
            20,
            "reconnect",
        )
        assert (
            len(live.api.runtime.bridge().service.list_sessions(live.api.user_id)) == 2
        )


# ---- the status port -----------------------------------------------------------------------
def run(coro):  # noqa: ANN001, ANN201
    return asyncio.run(coro)


def test_the_status_port_refuses_non_loopback_addresses():
    for host in ("0.0.0.0", "::", "192.168.1.5", "example.com", ""):
        with pytest.raises(StatusRefused):
            StatusServer({}, host=host)


def test_the_status_endpoint_needs_the_token_and_a_loopback_host_and_origin():
    async def scenario() -> list[tuple[int, str]]:
        server = StatusServer(
            {
                "state": "connected",
                "device_id": "brg_x",
                "secret": "never",
                "session_id": "s",
            },
            token="t" * 24,
        )
        port = await server.start()
        out: list[tuple[int, str]] = []

        async def get(
            path: str = "/status",
            token: str | None = "t" * 24,
            host: str | None = None,
            origin: str | None = None,
            method: str = "GET",
        ) -> None:
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            lines = [
                f"{method} {path} HTTP/1.1",
                f"Host: {host or f'127.0.0.1:{port}'}",
            ]
            if token:
                lines.append(f"Authorization: Bearer {token}")
            if origin:
                lines.append(f"Origin: {origin}")
            writer.write(("\r\n".join(lines) + "\r\n\r\n").encode())
            raw = await reader.read()
            writer.close()
            head, _, body = raw.decode().partition("\r\n\r\n")
            out.append((int(head.split(" ")[1]), body))

        await get()
        await get(token=None)
        await get(token="wrong" * 5)
        await get(host="evil.example.com")
        await get(host=f"localhost:{port}")
        await get(origin="https://evil.example.com")
        await get(path="/admin")
        await get(method="POST")
        await server.stop()
        return out

    results = run(scenario())
    assert [code for code, _ in results] == [200, 401, 401, 403, 200, 403, 404, 404]
    body = json.loads(results[0][1])
    assert body == {
        "state": "connected",
        "device_id": "brg_x",
        "session_id": "s",
    }  # whitelisted keys only; no secret


# ---- no listener ---------------------------------------------------------------------------
def listening_ports(pid: int) -> list[tuple[str, int]]:
    """Listening TCP sockets owned by ``pid`` (Linux /proc)."""
    inodes = set()
    for fd in Path(f"/proc/{pid}/fd").iterdir():
        try:
            target = os.readlink(fd)
        except OSError:
            continue
        if target.startswith("socket:["):
            inodes.add(target[8:-1])
    found = []
    for table, v6 in (("tcp", False), ("tcp6", True)):
        for line in Path(f"/proc/{pid}/net/{table}").read_text().splitlines()[1:]:
            fields = line.split()
            if fields[3] == "0A" and fields[9] in inodes:
                address, port = fields[1].split(":")
                if v6:
                    host = socket.inet_ntop(
                        socket.AF_INET6,
                        b"".join(
                            bytes.fromhex(address[i : i + 8])[::-1]
                            for i in range(0, 32, 8)
                        ),
                    )
                else:
                    host = socket.inet_ntoa(bytes.fromhex(address)[::-1])
                found.append((host, int(port, 16)))
    return found


def start_bridge_process(
    live: Live, tmp_path: Path, *extra: str
) -> subprocess.Popen[str]:
    http = live.http()
    home = tmp_path / "home"
    cli_pair(
        live.base, http.post("/bridge/pairings").json()["code"], "Process PC", home
    )
    env = {**os.environ, "PYTHONPATH": str(ROOT), "CADBRIDGE_HOME": str(home)}
    return subprocess.Popen(
        [sys.executable, "-m", "cad_bridge", "run", "--adapter", "mock", *extra],
        cwd=ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


@pytest.mark.skipif(
    not Path("/proc/self/net/tcp").exists(), reason="reads /proc (Linux)"
)
def test_the_bridge_process_owns_no_listening_socket_by_default(live: Live, tmp_path):  # noqa: ANN001
    process = start_bridge_process(live, tmp_path)
    try:
        eventually(
            lambda: bool(live.api.runtime.bridge().online_devices()),
            20,
            "the bridge process to connect",
        )
        assert listening_ports(process.pid) == []
    finally:
        process.terminate()
        process.wait(timeout=15)


@pytest.mark.skipif(
    not Path("/proc/self/net/tcp").exists(), reason="reads /proc (Linux)"
)
def test_the_optional_status_port_is_loopback_only_and_needs_the_token(
    live: Live, tmp_path
):  # noqa: ANN001
    process = start_bridge_process(live, tmp_path, "--status-port", "0")
    try:
        line = process.stdout.readline()
        assert line.startswith("Status: http://127.0.0.1:"), line
        port, token = (
            int(line.split("127.0.0.1:")[1].split("/")[0]),
            line.split("token: ")[1].strip(),
        )
        eventually(
            lambda: bool(live.api.runtime.bridge().online_devices()),
            20,
            "the bridge process to connect",
        )
        assert listening_ports(process.pid) == [
            ("127.0.0.1", port)
        ]  # one socket, loopback only
        assert httpx.get(f"http://127.0.0.1:{port}/status").status_code == 401
        good = httpx.get(
            f"http://127.0.0.1:{port}/status",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert (
            good.status_code == 200
            and good.json()["state"] == "connected"
            and "secret" not in good.text
        )
        assert (
            httpx.get(
                f"http://127.0.0.1:{port}/status",
                headers={"Authorization": f"Bearer {token}", "Host": "evil.test"},
            ).status_code
            == 403
        )
        # not reachable through any other address of this machine
        others = {
            a[4][0]
            for a in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
        } - {"127.0.0.1"}
        others |= {
            a[4][0]
            for a in socket.getaddrinfo(None, port, socket.AF_INET)
            if a[4][0] != "127.0.0.1"
        }
        for address in others:
            if address.startswith("127."):
                continue
            with (
                pytest.raises(OSError),
                socket.create_connection((address, port), timeout=2),
            ):
                pass
    finally:
        process.terminate()
        process.wait(timeout=15)


def test_the_bridge_refuses_a_non_loopback_status_host_on_the_command_line(tmp_path):  # noqa: ANN001
    assert (
        "--status-host" not in (ROOT / "cad_bridge" / "cli.py").read_text()
    )  # there is no such option to misuse
    out = subprocess.run(
        [sys.executable, "-m", "cad_bridge", "run", "--status-host", "0.0.0.0"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        env={**os.environ, "PYTHONPATH": str(ROOT), "CADBRIDGE_HOME": str(tmp_path)},
    )
    assert out.returncode == 2 and "unrecognized arguments" in out.stderr


# ---- isolation -----------------------------------------------------------------------------
def imports_of(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module.split(".")[0])
    return names


@pytest.mark.parametrize(
    "package,forbidden",
    [
        ("backend", {"cad_bridge"}),
        ("agent_core", {"cad_bridge"}),
        ("llm_gateway", {"cad_bridge"}),
        ("common", {"cad_bridge"}),
        (
            "cad_bridge",
            {
                "backend",
                "agent_core",
                "llm_gateway",
                "fastapi",
                "starlette",
                "sqlalchemy",
            },
        ),
    ],
)
def test_package_isolation(package: str, forbidden: set[str]):
    for path in (ROOT / package).rglob("*.py"):
        assert not (imports_of(path) & forbidden), (
            path.relative_to(ROOT).as_posix(),
            imports_of(path) & forbidden,
        )


def test_the_bridge_package_has_no_dynamic_code_execution():
    for path in (ROOT / "cad_bridge").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        for needle in ("exec(", "eval(", "os.system", "shell=True", "__import__("):
            assert needle not in text, (path.name, needle)
