import httpx

from apps.desktop.bridge_status import read_bridge_status

URL = "http://127.0.0.1:47900/status"


def transport(
    status: int = 200, body: dict | str | None = None, raises: bool = False
) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if raises:
            raise httpx.ConnectError("refused")
        assert request.headers["authorization"] == "Bearer tok"
        return (
            httpx.Response(status, json=body)
            if not isinstance(body, str)
            else httpx.Response(status, text=body)
        )

    return httpx.MockTransport(handler)


def test_states_are_mapped() -> None:
    for raw, expected in (
        ("connected", "online"),
        ("connecting", "connecting"),
        ("starting", "connecting"),
        ("offline", "offline"),
        ("stopped", "offline"),
        ("weird", "unknown"),
    ):
        got = read_bridge_status(
            URL,
            "tok",
            transport=transport(
                body={"state": raw, "adapter_id": "freecad", "device_id": "dev_1"}
            ),
        )
        assert got.state == expected
    assert got.adapter_id == "freecad" and got.device == "dev_1"


def test_unreachable_is_offline() -> None:
    assert (
        read_bridge_status(URL, "tok", transport=transport(raises=True)).state
        == "offline"
    )


def test_wrong_token_or_bad_answer_is_unknown() -> None:
    assert (
        read_bridge_status(URL, "tok", transport=transport(status=401, body={})).state
        == "unknown"
    )
    assert (
        read_bridge_status(URL, "tok", transport=transport(body="not json")).state
        == "unknown"
    )
    assert (
        read_bridge_status(URL, "tok", transport=transport(body=["x"])).state
        == "unknown"
    )


def test_not_configured_or_not_loopback_is_unknown_without_a_request() -> None:
    def refuse(_r: httpx.Request) -> httpx.Response:
        raise AssertionError("no request expected")

    t = httpx.MockTransport(refuse)
    assert read_bridge_status(None, "tok", transport=t).state == "unknown"
    assert read_bridge_status(URL, None, transport=t).state == "unknown"
    assert (
        read_bridge_status("http://example.com/status", "tok", transport=t).state
        == "unknown"
    )


def test_real_status_server_round_trip() -> None:
    import asyncio
    import threading

    from cad_bridge.status import StatusServer

    status = {
        "state": "connected",
        "adapter_id": "freecad",
        "device_id": "dev_9",
        "version": "1",
    }
    server = StatusServer(status, port=0, token="secret-token")
    loop = asyncio.new_event_loop()
    ready = threading.Event()
    port: list[int] = []

    def run() -> None:
        asyncio.set_event_loop(loop)
        port.append(loop.run_until_complete(server.start()))
        ready.set()
        loop.run_forever()

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    ready.wait(5)
    try:
        url = f"http://127.0.0.1:{port[0]}/status"
        assert read_bridge_status(url, "secret-token").state == "online"
        assert read_bridge_status(url, "wrong").state == "unknown"
    finally:
        asyncio.run_coroutine_threadsafe(server.stop(), loop).result(5)
        loop.call_soon_threadsafe(loop.stop)
        thread.join(5)
