"""F36 session 2: the model policy of a project, its budget and its usage. Every model is scripted; nothing leaves the machine."""

from __future__ import annotations

import threading
from datetime import UTC, datetime

import pytest
from api_support import ANSWERS, V1, Api, flagship_script

from backend.app.database.models import LLMCall, ProjectSettings
from backend.app.repositories.base import Scope
from backend.app.services.model_access import gateway_for
from common.errors import CADError, ErrorCode
from llm_gateway import FakeProvider, LLMGateway, Message, PrivacyPolicy
from llm_gateway.config import ProvidersConfig

PRICE = {
    "input_usd_per_mtok": 2.0,
    "output_usd_per_mtok": 10.0,
    "as_of": "2026-12-26",
}
KEY = "sk-live-abcdef123456"


def config(server_gate: bool = True) -> ProvidersConfig:
    cloud = {
        "kind": "anthropic",
        "model": "cloud-1",
        "api_key_env": "TEST_CLOUD_KEY",
        "max_output_tokens": 1000,
    }
    return ProvidersConfig.model_validate(
        {
            "default_provider": "ollama",
            "privacy": {"allow_external_data_transfer": server_gate},
            "providers": {
                "ollama": {"kind": "ollama", "model": "local-1"},
                "cloud": {**cloud, "price": PRICE},
                "unpriced": cloud,
            },
        }
    )


class World:
    def __init__(self, tmp_path, server_gate: bool = True) -> None:
        self.cloud = FakeProvider([], is_local=False, provider_id="cloud", model_id="cloud-1")  # fmt: skip
        self.built: list[int | None] = []

        def factory(name, cfg):
            self.built.append(cfg.providers[name].max_output_tokens)
            if cfg.providers[name].kind == "ollama":
                return self.api.provider
            return self.cloud

        self.api = Api(
            tmp_path, providers_config=lambda: config(server_gate), provider_factory=factory
        )  # fmt: skip
        self.api.runtime.gateway_factory = lambda: LLMGateway(
            self.api.provider,
            policy=PrivacyPolicy(allow_external_data_transfer=server_gate),
            sleep=lambda _: None,
        )
        self.project = self.api.project()
        self.url = f"{V1}/projects/{self.project}"
        self.scope = Scope(self.api.user_id, self.project)

    def put(self, client=None, **body):
        full = {"allow_external": True, "provider": "cloud", "daily_budget_usd": 1.0}
        return (client or self.api.client).put(
            f"{self.url}/settings/models", json={**full, **body}
        )

    def get(self):
        return self.api.client.get(f"{self.url}/settings/models").json()

    def rows(self) -> list[LLMCall]:
        with self.api.runtime.session_factory() as s:
            return list(s.query(LLMCall).order_by(LLMCall.created_at, LLMCall.id))

    def ask(self, text="hello"):
        gateway = gateway_for(self.api.runtime, self.scope, request_id="req_x")
        return gateway.chat([Message(role="user", content=text)])


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setenv("TEST_CLOUD_KEY", KEY)
    return World(tmp_path)


# ---- the policy ------------------------------------------------------------------------
def test_without_a_policy_the_project_is_local_only(world):
    got = world.get()
    assert got["policy"] == {
        "allow_external": False,
        "provider": None,
        "max_output_tokens": None,
        "daily_budget_usd": None,
    }
    assert got["effective"]["is_local"] is True and got["external_allowed_by_server"]
    assert [c["name"] for c in got["choices"]] == ["ollama", "cloud", "unpriced"]
    cloud = got["choices"][1]
    assert cloud["configured"] is True and cloud["selectable"] is True
    assert got["choices"][2]["selectable"] is False
    assert KEY not in str(got)


def test_an_external_server_default_is_refused_without_a_policy(world):
    world.api.runtime.gateway_factory = lambda: LLMGateway(
        world.cloud, policy=PrivacyPolicy(allow_external_data_transfer=True)
    )
    result = world.ask()
    assert result.error.code == ErrorCode.PERMISSION_DENIED and world.cloud.calls == []


def test_choosing_a_cloud_model_is_saved_and_audited(world):
    saved = world.put(max_output_tokens=500)
    assert saved.status_code == 200, saved.text
    assert saved.json()["effective"] == {
        "provider": "cloud",
        "model": "cloud-1",
        "is_local": False,
    }
    assert saved.json()["updated_by"] == world.api.user_id
    world.cloud.queue("hi")
    assert world.ask().ok
    assert world.built[-1] == 500  # the smaller of the two limits
    events = world.api.client.get(
        f"{world.url}/audit", params={"kind": "model_policy_changed"}
    ).json()["items"]
    assert events[0]["data"]["before"]["provider"] is None
    assert events[0]["data"]["after"] == {
        "allow_external": True,
        "provider": "cloud",
        "output_limit": 500,
        "daily_budget_usd": 1.0,
    }


def test_a_project_cannot_raise_the_limit_of_the_server(world):
    assert world.put(max_output_tokens=5000).status_code == 200
    world.cloud.queue("hi")
    world.ask()
    assert world.built[-1] == 1000


@pytest.mark.parametrize(
    "body,words",
    [
        ({"provider": "nope"}, "not a model"),
        ({"allow_external": False}, "permission"),
        ({"daily_budget_usd": None}, "budget"),
        ({"provider": "unpriced"}, "price"),
    ],
)
def test_a_policy_that_makes_no_sense_is_refused(world, body, words):
    refused = world.put(**body)
    assert refused.status_code == 422 or refused.status_code == 400, refused.text
    assert words in refused.json()["error"]["message"]
    assert world.get()["policy"]["provider"] is None


def test_the_server_gate_wins(tmp_path):
    closed = World(tmp_path, server_gate=False)
    refused = closed.put()
    assert refused.json()["error"]["code"] == "INVALID_PARAMETERS"
    assert "server" in refused.json()["error"]["message"]
    assert closed.get()["external_allowed_by_server"] is False


def test_closing_the_server_gate_later_stops_calls(world):
    world.put()
    world.api.runtime.gateway_factory = lambda: LLMGateway(world.api.provider)
    assert world.ask().error.code == ErrorCode.PERMISSION_DENIED
    assert world.cloud.calls == [] and world.rows() == []


def test_a_model_that_left_the_server_file_is_an_error_not_another_model(world):
    world.put()
    slim = config()
    del slim.providers["cloud"]
    world.api.runtime.providers_config = lambda: slim
    with pytest.raises(CADError) as err:
        world.ask()
    assert err.value.code == ErrorCode.INVALID_PARAMETERS
    assert world.get()["effective"] is None  # the page still opens


# ---- roles -----------------------------------------------------------------------------
@pytest.mark.parametrize(
    "role,settings,usage",
    [("admin", 200, 200), ("engineer", 403, 403), ("reviewer", 403, 200), ("viewer", 403, 403)],
)  # fmt: skip
def test_roles(world, role, settings, usage):
    client = world.api.add_member(world.project, f"{role}@example.test", role)
    assert client.get(f"{world.url}/settings/models").status_code == settings
    assert world.put(client).status_code == settings
    assert client.get(f"{world.url}/usage").status_code == usage


def test_another_project_is_not_found(world):
    stranger = world.api.sign_in("mallory@example.test")
    for path in ("settings/models", "usage"):
        assert stranger.get(f"{world.url}/{path}").status_code == 404


# ---- budget and ledger -----------------------------------------------------------------
def test_a_call_is_recorded_with_its_cost_and_without_text(world):
    world.put()
    world.cloud.queue("SECRET-ANSWER")
    assert world.ask("SECRET-QUESTION").ok
    row = world.rows()[0]
    assert (row.outcome, row.provider, row.model) == ("ok", "cloud", "cloud-1")
    assert row.request_id == "req_x" and row.is_local is False
    assert row.cost_microusd == row.input_tokens * 2 + row.output_tokens * 10
    assert "SECRET" not in str({c.name: getattr(row, c.name) for c in row.__table__.columns})  # fmt: skip


def test_the_budget_stops_the_call_before_it_is_sent(world):
    world.put(daily_budget_usd=0.001)
    world.cloud.queue("never")
    result = world.ask()
    assert result.error.code == ErrorCode.RATE_LIMITED and not result.error.retryable
    assert "budget" in result.error.message and "00:00 UTC" in result.error.message
    assert result.error.details["reason"] == "budget_exceeded"
    assert world.cloud.calls == [] and world.rows() == []


def test_two_calls_at_once_cannot_both_take_the_last_of_the_budget(world):
    world.put(daily_budget_usd=0.02)  # one call reserves about 0.012
    inside, go = threading.Event(), threading.Event()

    def slow(_messages):
        inside.set()
        go.wait(10)
        return "done"

    world.cloud.queue(slow, "second")
    first: list = []
    thread = threading.Thread(target=lambda: first.append(world.ask()))
    thread.start()
    assert inside.wait(10)
    second = world.ask()
    go.set()
    thread.join(10)
    assert second.error.code == ErrorCode.RATE_LIMITED
    assert first[0].ok and len(world.cloud.calls) == 1
    assert world.ask().ok  # the real cost was small, so there is room again


def test_many_reservations_at_once_stay_inside_the_budget(world):
    world.put(daily_budget_usd=0.03)
    go = threading.Event()

    def slow(_messages):
        go.wait(10)
        return "done"

    world.cloud.queue(*[slow] * 8)
    results: list = []
    threads = [
        threading.Thread(target=lambda: results.append(world.ask())) for _ in range(8)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(0.4)
    go.set()
    for t in threads:
        t.join(10)
    assert len(results) == 8
    assert sum(r.ok for r in results) == 2  # 2 x 0.012 fits into 0.03, 3 x does not


def test_yesterday_does_not_count(world):
    world.put(daily_budget_usd=0.02)
    with world.api.runtime.session_factory.begin() as s:
        s.add(
            LLMCall(
                id="llm_old", project_id=world.project, provider="cloud", model="cloud-1",
                step="x", is_local=False, outcome="ok", cost_microusd=20_000,
                created_at="2020-01-01T23:59:59+00:00",
            )
        )  # fmt: skip
    world.cloud.queue("hi")
    assert world.ask().ok


def _billed(reason: str) -> CADError:
    return CADError(
        ErrorCode.LLM_OUTPUT_INVALID,
        "x",
        retryable=False,
        details={
            "reason": reason,
            "usage": {"prompt_tokens": 100, "completion_tokens": 10},
        },
    )


def _failed(**details) -> CADError:
    return CADError(ErrorCode.LLM_UNAVAILABLE, "x", retryable=False, details=details)


@pytest.mark.parametrize(
    "error,outcome,cost",
    [
        (_billed("model_refused"), "model_refused", 300),
        (_failed(reason="request_rejected", status=400), "request_rejected", 0),
        (_failed(reason="ConnectError"), "ConnectError", 0),
        (_failed(reason="ReadTimeout"), "ReadTimeout", None),
    ],
)
def test_failed_calls_are_recorded_with_what_they_may_have_cost(world, error, outcome, cost):  # fmt: skip
    world.put()
    world.cloud.queue(error)
    assert not world.ask().ok
    row = world.rows()[0]
    assert row.outcome == outcome
    if cost is None:  # nobody knows whether it was billed: the reserved amount stays
        assert row.cost_microusd > 10_000
    else:
        assert row.cost_microusd == cost


def test_a_crash_inside_the_provider_leaves_no_open_reservation(world):
    world.put()
    world.cloud.queue(RuntimeError("boom"))
    with pytest.raises(RuntimeError):
        world.ask()
    assert world.rows()[0].outcome == "crashed"


# ---- usage and the request -------------------------------------------------------------
def test_a_request_shows_the_model_that_answered(world):
    world.put()
    world.cloud.queue(*flagship_script())
    view = world.api.submit_settled(world.project, script=False)
    assert view["awaiting"] == "clarification", view
    assert view["model"]["id"] == "cloud-1" and view["model"]["is_local"] is False
    assert view["model"]["calls"] == 2 and view["model"]["cost_usd"] > 0
    done = world.api.post_settled(
        world.project, view["id"], "clarifications", {"answers": ANSWERS}
    )
    assert done["model"]["id"] == "cloud-1"

    today = datetime.now(UTC).date().isoformat()
    usage = world.api.client.get(f"{world.url}/usage").json()
    assert usage["to"] == today and usage["total"]["calls"] == 2
    item = usage["items"][0]
    assert (item["day"], item["provider"], item["model"]) == (today, "cloud", "cloud-1")
    assert item["cost_usd"] == pytest.approx(view["model"]["cost_usd"])
    assert world.get()["spent_today_usd"] == pytest.approx(item["cost_usd"])


def test_a_local_request_costs_nothing_and_is_counted(world):
    view = world.api.submit_settled(world.project)
    assert view["model"] == {"id": "fake-model", "provider": "fake", "is_local": True, "calls": 2, "cost_usd": 0.0}  # fmt: skip


def test_an_exhausted_budget_is_the_error_of_the_request(world):
    world.put(daily_budget_usd=0.001)
    view = world.api.submit_settled(world.project, script=False)
    assert view["error"]["code"] == "RATE_LIMITED"
    assert "budget" in view["error"]["message"] and view["model"] is None


@pytest.mark.parametrize(
    "query", ["from=2026-02-30", "from=2026-12-02&to=2026-12-01", "from=2020-01-01&to=2026-01-01"]
)  # fmt: skip
def test_usage_refuses_a_bad_period(world, query):
    answer = world.api.client.get(f"{world.url}/usage?{query}")
    assert answer.json()["error"]["code"] == "INVALID_PARAMETERS"


def test_every_member_sees_where_the_text_goes(world):
    viewer = world.api.add_member(world.project, "viewer@example.test", "viewer")
    assert viewer.get(world.url).json()["model"] == {"id": "fake-model", "is_local": True}  # fmt: skip
    world.put()
    assert viewer.get(world.url).json()["model"] == {"id": "cloud-1", "is_local": False}


# ---- a cloud model is always chosen by name (D-079) --------------------------------------
def _cloud_is_the_server_default(world) -> None:
    world.api.runtime.gateway_factory = lambda: LLMGateway(
        world.cloud,
        policy=PrivacyPolicy(allow_external_data_transfer=True),
        sleep=lambda _: None,
    )


def test_consent_and_budget_do_not_choose_a_cloud_server_default(world):
    _cloud_is_the_server_default(world)
    with world.api.runtime.session_factory.begin() as s:  # past the API on purpose
        policy = {"allow_external": True, "provider": None, "daily_budget_usd": 5.0}
        s.add(ProjectSettings(project_id=world.project, llm_policy=policy))
    world.cloud.queue("never")
    result = world.ask()
    assert world.cloud.calls == [] and world.rows() == []
    assert result.error.code == ErrorCode.PERMISSION_DENIED


def test_consent_without_a_named_model_is_not_saved(world):
    _cloud_is_the_server_default(world)
    refused = world.put(provider=None)
    assert refused.json()["error"]["code"] == "INVALID_PARAMETERS"
    assert "by name" in refused.json()["error"]["message"]
    assert world.put().status_code == 200  # the same model, chosen by name
    world.cloud.queue("hi")
    assert world.ask().ok
