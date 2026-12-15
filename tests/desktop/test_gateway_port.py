import socket
from pathlib import Path

import httpx

from apps.desktop.gateway import GatewayServer
from apps.desktop.settings import DEFAULT_GATEWAY_PORT
from tests.desktop.support import make_dist


def hold(port: int = 0) -> socket.socket:
    sock = socket.socket()
    sock.bind(("127.0.0.1", port))
    sock.listen(1)
    return sock


def free_port() -> int:
    sock = hold()
    port = sock.getsockname()[1]
    sock.close()
    return port


def check_fallback(tmp_path: Path, preferred: int) -> None:
    holder = hold(preferred)
    server = GatewayServer(
        make_dist(tmp_path / "dist"), "http://127.0.0.1:9", preferred
    )
    try:
        info = server.start()
        assert (
            info.fell_back is True
            and info.preferred_port == preferred
            and info.port != preferred
        )
        assert httpx.get(info.origin + "/").status_code == 200
        notice = info.notice or ""
        assert str(preferred) in notice and str(info.port) in notice
        assert "sign in again" in notice
        assert "different origin" in notice
    finally:
        server.stop()
        holder.close()


def test_default_port_busy_falls_back(tmp_path: Path) -> None:
    try:
        holder = hold(DEFAULT_GATEWAY_PORT)
    except OSError:  # something on this machine really holds 47800: the fallback is exercised for real
        server = GatewayServer(
            make_dist(tmp_path / "dist"), "http://127.0.0.1:9", DEFAULT_GATEWAY_PORT
        )
        try:
            info = server.start()
            assert info.fell_back and "sign in again" in (info.notice or "")
        finally:
            server.stop()
        return
    holder.close()
    check_fallback(tmp_path, DEFAULT_GATEWAY_PORT)


def test_configured_port_busy_falls_back(tmp_path: Path) -> None:
    check_fallback(tmp_path, free_port())


def test_free_preferred_port_has_no_fallback_and_no_notice(tmp_path: Path) -> None:
    preferred = free_port()
    server = GatewayServer(
        make_dist(tmp_path / "dist"), "http://127.0.0.1:9", preferred
    )
    try:
        info = server.start()
        assert (
            info.fell_back is False and info.port == preferred and info.notice is None
        )
    finally:
        server.stop()
