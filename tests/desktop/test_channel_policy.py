import base64
from pathlib import Path

from apps.desktop.channel import ALLOWED_CALLS, BridgeStatus, ChannelPolicy

ORIGIN = "http://127.0.0.1:47800"


def policy(
    tmp_path: Path,
    picked: Path | None = None,
    revealed: list[Path] | None = None,
    max_bytes: int = 1000,
) -> ChannelPolicy:
    roots = tmp_path / "downloads"
    roots.mkdir(exist_ok=True)
    return ChannelPolicy(
        ORIGIN,
        reveal_roots=[roots],
        pick_file=lambda kind: picked,
        reveal=lambda p: (revealed if revealed is not None else []).append(p) or True,
        bridge_status=lambda: BridgeStatus(
            state="online", adapter_id="freecad", device="Office PC"
        ),
        max_file_bytes=max_bytes,
    )


def code(result: dict) -> str | None:
    return (result["error"] or {}).get("code")


def test_allowlist_is_exactly_three_calls() -> None:
    assert ALLOWED_CALLS == ("openFileDialog", "revealInFolder", "bridgeStatus")


def test_unlisted_calls_are_rejected(tmp_path: Path) -> None:
    p = policy(tmp_path)
    for name in (
        "openUrl",
        "runCommand",
        "readFile",
        "__class__",
        "openFileDialog ",
        "",
        "BRIDGESTATUS",
    ):
        result = p.call(ORIGIN, name, {})
        assert not result["ok"] and code(result) == "PERMISSION_DENIED", name


def test_other_origins_are_rejected(tmp_path: Path) -> None:
    p = policy(tmp_path)
    for origin in (
        "http://evil.example",
        "http://127.0.0.1:47801",
        "https://127.0.0.1:47800",
        "null",
        "",
    ):
        assert code(p.call(origin, "bridgeStatus", {})) == "PERMISSION_DENIED", origin
    assert p.call(ORIGIN + "/", "bridgeStatus", {})["ok"]


def test_bridge_status_returns_the_provider_value(tmp_path: Path) -> None:
    data = policy(tmp_path).call(ORIGIN, "bridgeStatus", {})["data"]
    assert data["state"] == "online" and data["device"] == "Office PC"


def test_bad_arguments_are_rejected(tmp_path: Path) -> None:
    p = policy(tmp_path)
    assert code(p.call(ORIGIN, "bridgeStatus", {"extra": 1})) == "INVALID_PARAMETERS"
    assert (
        code(p.call(ORIGIN, "openFileDialog", {"kind": "exe"})) == "INVALID_PARAMETERS"
    )
    assert code(p.call(ORIGIN, "openFileDialog", {"kind": 5})) == "INVALID_PARAMETERS"
    assert code(p.call(ORIGIN, "revealInFolder", {})) == "INVALID_PARAMETERS"
    assert (
        code(p.call(ORIGIN, "revealInFolder", {"artifact_path": "x" * 2000}))
        == "INVALID_PARAMETERS"
    )


def test_open_file_returns_content_but_never_the_path(tmp_path: Path) -> None:
    file = tmp_path / "plate.FCStd"
    file.write_bytes(b"PK\x03\x04data")
    result = policy(tmp_path, picked=file).call(
        ORIGIN, "openFileDialog", {"kind": "fcstd"}
    )
    assert result["ok"]
    data = result["data"]
    assert data["name"] == "plate.FCStd" and data["size"] == 8
    assert base64.b64decode(data["data_base64"]) == b"PK\x03\x04data"
    assert str(tmp_path) not in str(result)


def test_open_file_cancelled_and_oversized(tmp_path: Path) -> None:
    assert (
        policy(tmp_path, picked=None).call(ORIGIN, "openFileDialog", {})["data"] is None
    )
    big = tmp_path / "big.FCStd"
    big.write_bytes(b"0" * 2000)
    result = policy(tmp_path, picked=big, max_bytes=1000).call(
        ORIGIN, "openFileDialog", {}
    )
    assert (
        code(result) == "INVALID_PARAMETERS"
        and result["error"]["details"]["reason"] == "file_too_large"
    )


def test_reveal_only_inside_allowed_roots(tmp_path: Path) -> None:
    seen: list[Path] = []
    p = policy(tmp_path, revealed=seen)
    inside = tmp_path / "downloads" / "part.step"
    inside.write_text("x")
    assert p.call(ORIGIN, "revealInFolder", {"artifact_path": str(inside)})["data"] == {
        "revealed": True
    }
    assert seen == [inside.resolve()]
    outside = tmp_path / "other.txt"
    outside.write_text("x")
    for bad in (
        str(outside),
        "../other.txt",
        "downloads/part.step",
        str(tmp_path / "downloads" / ".." / "other.txt"),
        "/etc/passwd",
    ):
        assert (
            code(p.call(ORIGIN, "revealInFolder", {"artifact_path": bad}))
            == "PERMISSION_DENIED"
        ), bad
    assert seen == [inside.resolve()]


def test_reveal_refuses_a_link_that_leaves_the_root(tmp_path: Path) -> None:
    p = policy(tmp_path)
    target = tmp_path / "private"
    target.mkdir()
    link = tmp_path / "downloads" / "link"
    link.symlink_to(target)
    assert (
        code(p.call(ORIGIN, "revealInFolder", {"artifact_path": str(link)}))
        == "PERMISSION_DENIED"
    )
