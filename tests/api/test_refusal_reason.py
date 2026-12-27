"""F57-REFUSAL-HINT (D-082): a failed request says why with one of a few fixed words, and with nothing else."""

from __future__ import annotations

from typing import Any

import pytest
from api_support import V1, Api

from backend.app.database.models import ExecutionJob
from backend.app.services import agent_graph
from backend.app.services.jobs import job_view
from llm_gateway import FakeProvider

PLAIN = {"code", "message", "retryable"}
CODE = "CAPABILITY_UNSUPPORTED"


def refuse(api: Api, text: str, intent: str) -> dict[str, dict[str, Any]]:
    """The error of a refused request in the three places where a client can read it."""
    project = api.project()
    api.provider = FakeProvider(
        [{"intent": intent, "confidence": 1.0, "reason": "test"}]
    )
    sent = api.client.post(f"{V1}/projects/{project}/requests", json={"text": text})
    assert sent.status_code == 202, sent.text
    view = api.settle(project, sent.json()["id"])
    job = f"{V1}/projects/{project}/jobs/{view['job_id']}"
    last = api.client.get(f"{job}/events").json()["items"][-1]
    assert last["type"] == "failed"
    return {
        "request": view["error"],
        "job": api.client.get(job).json()["error"],
        "event": last["payload"]["error"],
    }


@pytest.fixture
def api(tmp_path):
    made = Api(tmp_path)
    yield made
    made.runtime.close()


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("Design an L-shaped bracket 100 mm long.", "unsupported_shape"),
        ("length 120 mm, width 80 mm, height 40 mm", "no_shape_named"),
    ],
)
def test_a_refused_shape_carries_its_reason_and_nothing_else(api, text, reason):
    for place, error in refuse(api, text, "create_box").items():
        assert error.get("reason") == reason, place
        assert set(error) == PLAIN | {"reason"}, place
        assert error["code"] == CODE, place


def test_a_request_the_model_does_not_know_carries_no_reason(api):
    for place, error in refuse(api, "Design a car.", "unsupported").items():
        assert error["code"] == CODE and set(error) == PLAIN, place


@pytest.mark.parametrize("reason", ["unsupported_shape", "no_shape_named"])
def test_the_rest_of_the_details_is_never_sent(reason):
    error = agent_graph.public_error(
        {
            "code": CODE,
            "message": "m",
            "retryable": False,
            "details": {"reason": reason, "words": "user text", "path": "/home/x"},
        }
    )
    assert error == {"code": CODE, "message": "m", "retryable": False, "reason": reason}


@pytest.mark.parametrize(
    ("code", "reason"),
    [
        (CODE, "unsupported_intent"),  # a real internal reason that is not on the list
        (CODE, "the user's words"),
        (CODE, "UNSUPPORTED_SHAPE"),
        (CODE, ""),
        (CODE, None),
        (CODE, ["unsupported_shape"]),
        (CODE, {"unsupported_shape": 1}),
        ("EXECUTION_FAILED", "unsupported_shape"),  # listed for another code
    ],
)
def test_an_unlisted_value_is_never_sent(code, reason):
    stored = {"code": code, "message": "m", "retryable": False}
    for error in (
        stored | {"details": {"reason": reason}},
        stored | {"reason": reason},
    ):
        assert agent_graph.public_error(error) == stored
        assert job_view(ExecutionJob(error=error))["error"] == stored


def test_the_list_is_closed():
    """A new value needs a decision (D-082) and a line in CONTRACTS C2."""
    assert set(agent_graph.PUBLIC_REASONS) == {
        (CODE, "unsupported_shape"),
        (CODE, "no_shape_named"),
    }


def test_a_job_stored_before_the_field_existed_stays_without_it():
    stored = {"code": CODE, "message": "m", "retryable": False}
    assert job_view(ExecutionJob(error=stored))["error"] == stored
    assert job_view(ExecutionJob(error=None))["error"] is None
