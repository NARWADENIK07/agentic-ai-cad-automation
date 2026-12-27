"""D-082 changes nothing for assistants: the MCP tools do not pass the new field on."""

from __future__ import annotations

import pytest

pytest.importorskip("mcp")

from mcp_server.views import request_state

ERROR = {
    "code": "CAPABILITY_UNSUPPORTED",
    "message": "The studio cannot build this shape yet.",
    "retryable": False,
}


def _answer(error: dict) -> dict:
    view = {
        "id": "req_1",
        "project_id": "proj_1",
        "status": "failed",
        "job_status": "failed",
        "questions": [],
        "error": error,
    }
    return request_state(view, "http://127.0.0.1:8000").model_dump(mode="json")


@pytest.mark.parametrize("reason", ["unsupported_shape", "no_shape_named"])
def test_the_answer_of_a_tool_is_the_same_with_and_without_the_reason(reason):
    answer = _answer(ERROR | {"reason": reason})
    assert answer == _answer(ERROR)
    assert answer["error"] == ERROR
