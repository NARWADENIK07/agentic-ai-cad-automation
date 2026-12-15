import asyncio
import socket
from pathlib import Path

import httpx
import pytest
import websockets

from apps.desktop.gateway import GatewayServer
from tests.desktop.support import make_dist, serve, upstream_app


@pytest.fixture()
def gateway(tmp_path: Path):
    dist = make_dist(tmp_path / "dist")
    with serve(upstream_app()) as upstream:
        server = GatewayServer(dist, upstream, 0)
        info = server.start()
        try:
            yield info.origin
        finally:
            server.stop()


def test_serves_index_asset_and_spa_fallback(gateway: str) -> None:
    index = httpx.get(gateway + "/")
    assert (
        index.status_code == 200
        and "CAD Studio" in index.text
        and index.headers["cache-control"] == "no-cache"
    )
    assert httpx.get(gateway + "/assets/app.js").text == "console.log(1)"
    deep = httpx.get(gateway + "/c/conv_123")
    assert deep.status_code == 200 and "CAD Studio" in deep.text
    assert httpx.get(gateway + "/assets/missing.js").status_code == 404


def test_no_path_traversal_out_of_dist(gateway: str) -> None:
    host, port = gateway[7:].split(":")
    for path in (
        "/../secret.txt",
        "/%2e%2e/secret.txt",
        "/assets/../../secret.txt",
        "/..%2fsecret.txt",
    ):
        with socket.create_connection((host, int(port))) as raw:
            raw.sendall(
                f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\nConnection: close\r\n\r\n".encode()
            )
            data = b""
            while chunk := raw.recv(4096):
                data += chunk
        assert b"outside" not in data, path


def test_http_is_forwarded_with_status_body_and_query(gateway: str) -> None:
    reply = httpx.post(
        gateway + "/api/v1/echo?a=1",
        content=b"x" * 5000,
        headers={"Authorization": "Bearer t", "Origin": gateway},
    )
    body = reply.json()
    assert (
        reply.status_code == 200
        and body["method"] == "POST"
        and body["length"] == 5000
        and body["query"] == "a=1"
    )
    assert (
        body["authorization"] == "Bearer t" and body["origin"] is None
    )  # origin is not forwarded
    assert reply.headers["x-upstream"] == "yes"
    missing = httpx.get(gateway + "/api/v1/missing")
    assert missing.status_code == 404 and missing.json()["error"]["code"] == "NOT_FOUND"


def test_api_prefix_never_falls_back_to_the_app(gateway: str) -> None:
    assert httpx.get(gateway + "/api").status_code == 404


def test_websocket_is_forwarded(gateway: str) -> None:
    async def talk() -> str:
        async with websockets.connect(
            gateway.replace("http", "ws") + "/api/v1/ws/echo?after=3"
        ) as ws:
            await ws.send("hello")
            return await ws.recv()

    assert asyncio.run(talk()) == "echo:hello:after=3"


def test_upstream_down_gives_a_502_envelope_without_the_address(tmp_path: Path) -> None:
    dead = socket.socket()
    dead.bind(("127.0.0.1", 0))
    port = dead.getsockname()[1]
    dead.close()
    server = GatewayServer(make_dist(tmp_path / "dist"), f"http://127.0.0.1:{port}", 0)
    info = server.start()
    try:
        reply = httpx.get(info.origin + "/api/v1/health")
        assert reply.status_code == 502
        error = reply.json()["error"]
        assert error["code"] == "SESSION_UNAVAILABLE" and error["retryable"] is True
        assert str(port) not in reply.text and "127.0.0.1" not in reply.text
        assert (
            "CAD Studio" in httpx.get(info.origin + "/").text
        )  # the app still loads offline
    finally:
        server.stop()


def test_gateway_binds_loopback_only(gateway: str) -> None:
    assert gateway.startswith("http://127.0.0.1:")


def test_tokens_and_bodies_are_not_logged(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    dist = make_dist(tmp_path / "dist")
    with caplog.at_level("DEBUG"), serve(upstream_app()) as upstream:
        server = GatewayServer(dist, upstream, 0)
        info = server.start()
        try:
            httpx.post(
                info.origin + "/api/v1/echo",
                content=b"payload-123",
                headers={"Authorization": "Bearer SECRETTOKEN"},
            )
        finally:
            server.stop()
    assert "SECRETTOKEN" not in caplog.text and "payload-123" not in caplog.text
