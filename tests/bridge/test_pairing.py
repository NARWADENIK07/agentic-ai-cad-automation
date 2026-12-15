"""Pairing codes, device secrets and device ownership (F19)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from backend.app.database.models import BridgeDevice, BridgePairing
from bridge_support import V1, Api, auth_events


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 15, 10, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kw: float) -> None:
        self.now += timedelta(**kw)


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def api(tmp_path, clock):  # noqa: ANN001, ANN201
    instance = Api(tmp_path, bridge_options={"clock": clock})
    yield instance
    instance.runtime.close()


def new_code(api: Api, client=None) -> str:  # noqa: ANN001
    response = (client or api.client).post(f"{V1}/bridge/pairings")
    assert response.status_code == 201, response.text
    assert response.headers["cache-control"] == "no-store"
    return response.json()["code"]


def pair(api: Api, code: str, name: str = "Office PC"):  # noqa: ANN201
    return api.anonymous().post(
        f"{V1}/bridge/pair", json={"code": code, "name": name, "platform": "Linux"}
    )


def test_pairing_succeeds_once_and_a_reused_code_fails(api: Api):
    code = new_code(api)
    first = pair(api, code)
    assert first.status_code == 201, first.text
    body = first.json()
    assert (
        body["device_secret"].startswith("cbs_")
        and len(body["device_secret"]) > 40
        and body["device_id"].startswith("brg_")
    )
    second = pair(api, code)
    assert second.status_code == 401
    assert second.json()["error"]["code"] == "AUTHENTICATION_REQUIRED"
    assert any(
        e.data["reason"] == "used" for e in auth_events(api, "bridge_pair_failed")
    )
    assert len(auth_events(api, "bridge_paired")) == 1


def test_an_expired_code_fails_and_a_code_is_good_just_before_expiry(
    api: Api, clock: Clock
):
    old, fresh = new_code(api), None
    clock.advance(minutes=10, seconds=1)
    assert pair(api, old).status_code == 401
    assert any(
        e.data["reason"] == "expired" for e in auth_events(api, "bridge_pair_failed")
    )
    fresh = new_code(api)
    clock.advance(minutes=9, seconds=59)
    assert pair(api, fresh).status_code == 201


def test_code_formats_are_forgiving_and_every_refusal_reads_the_same(api: Api):
    code = new_code(api)
    wrong = pair(api, "ZZZZ-ZZZZ")
    assert wrong.status_code == 401
    assert (
        pair(api, code.lower().replace("-", " ")).status_code == 201
    )  # case, dash and space are not significant
    used = pair(api, code)
    assert (
        used.json()["error"]["message"] == wrong.json()["error"]["message"]
    )  # unknown and used codes look alike


def test_codes_and_secrets_are_stored_only_as_hashes(api: Api):
    code = new_code(api)
    secret = pair(api, code).json()["device_secret"]
    with api.runtime.session_factory() as session:
        pairing = session.scalars(select(BridgePairing)).one()
        device = session.scalars(select(BridgeDevice)).one()
    plain = code.replace("-", "")
    for stored in (pairing.code_hash, device.secret_hash):
        assert len(stored) == 64 and plain not in stored and secret not in stored
    assert (
        pairing.used_at
        and pairing.device_id == device.id
        and device.user_id == api.user_id
    )
    for kind in (
        "bridge_pairing_created",
        "bridge_paired",
    ):  # the audit trail carries no code and no secret
        for event in auth_events(api, kind):
            assert plain not in str(event.data) and secret not in str(event.data)


def test_wrong_codes_are_rate_limited_and_audited(tmp_path):  # noqa: ANN001
    api = Api(tmp_path)
    api.runtime.auth_settings = type(api.runtime.auth_settings)(
        secret="t" * 48, rate_limit=3
    )
    api.runtime._bridge = None  # rebuild the hub with the stricter limit
    try:
        codes = [pair(api, f"WRONG{i:03d}").status_code for i in range(5)]
        assert codes[:3] == [401, 401, 401] and codes[3:] == [429, 429]
        assert auth_events(api, "rate_limited")
    finally:
        api.runtime.close()


def test_no_more_than_five_open_codes_per_user(api: Api):
    for _ in range(5):
        new_code(api)
    response = api.client.post(f"{V1}/bridge/pairings")
    assert (
        response.status_code == 429
        and response.json()["error"]["code"] == "RATE_LIMITED"
    )
    assert new_code(api, api.sign_in("bob@example.test"))  # another user is unaffected


def test_pairing_routes_need_a_signed_in_user_but_pair_does_not(api: Api):
    anon = api.anonymous()
    assert anon.post(f"{V1}/bridge/pairings").status_code == 401
    assert anon.get(f"{V1}/bridge/devices").status_code == 401
    assert anon.delete(f"{V1}/bridge/devices/brg_x").status_code == 401
    assert anon.get(f"{V1}/bridge/sessions").status_code == 401
    assert (
        anon.post(
            f"{V1}/bridge/pair", json={"code": "AAAAAAAA", "name": "x"}
        ).status_code
        == 401
    )  # reached the code check


def test_devices_are_private_to_their_owner(api: Api):
    secret = pair(api, new_code(api)).json()
    bob = api.sign_in("bob@example.test")
    assert [
        d["id"] for d in api.client.get(f"{V1}/bridge/devices").json()["items"]
    ] == [secret["device_id"]]
    assert bob.get(f"{V1}/bridge/devices").json()["items"] == []
    denied = bob.delete(f"{V1}/bridge/devices/{secret['device_id']}")
    assert denied.status_code == 404 and denied.json()["error"]["code"] == "NOT_FOUND"
    assert (
        api.client.get(f"{V1}/bridge/devices").json()["items"][0]["status"] == "offline"
    )  # still not revoked
    assert "device_secret" not in api.client.get(f"{V1}/bridge/devices").text


def test_revoking_marks_the_device_and_is_audited(api: Api):
    paired = pair(api, new_code(api)).json()
    assert (
        api.client.delete(f"{V1}/bridge/devices/{paired['device_id']}").status_code
        == 204
    )
    item = api.client.get(f"{V1}/bridge/devices").json()["items"][0]
    assert item["status"] == "revoked" and item["revoked_at"]
    assert len(auth_events(api, "bridge_revoked")) == 1


def test_the_device_secret_lasts_thirty_days(api: Api, clock: Clock):
    paired = pair(api, new_code(api)).json()
    expires = datetime.fromisoformat(paired["expires_at"])
    assert expires - clock.now == timedelta(days=30)


def test_the_bridge_is_listed_as_an_adapter_and_unavailable_while_offline(api: Api):
    items = {i["id"]: i for i in api.client.get(f"{V1}/adapters").json()["items"]}
    assert items["bridge"]["available"] is False and "mock" in items
