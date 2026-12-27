"""F36: the OpenAI-compatible chat provider, against a scripted server."""

from __future__ import annotations

import pytest
from llm_cloud_support import KEY, USER, Server, gateway

from agent_core.graph.nodes.classify import IntentClassification
from common.errors import CADError, ErrorCode
from llm_gateway import (
    ImagePart,
    Message,
    OpenAICompatibleProvider,
    OpenAIProvider,
)

GOOD = '{"intent": "create_box", "confidence": 0.9, "reason": "a box"}'
LOCAL = "http://127.0.0.1:8000/v1"


def reply(content: str | None = GOOD, finish: str = "stop", **message):
    return {
        "model": "m-2026-01-01",
        "choices": [
            {
                "finish_reason": finish,
                "message": {"role": "assistant", "content": content, **message},
            }
        ],
        "usage": {"prompt_tokens": 50, "completion_tokens": 9},
    }


def cloud(server: Server, **kw) -> OpenAIProvider:
    kw.setdefault("environ", {"OPENAI_API_KEY": KEY})
    return OpenAIProvider(model="m", transport=server.transport, **kw)


def test_request_and_answer_mapping():
    server = Server((200, reply()))
    gw, _ = gateway(cloud(server, max_output_tokens=900, effort="low"))
    res = gw.structured(USER, IntentClassification)
    assert res.ok and res.data.value.intent == "create_box"
    assert res.data.usage.prompt_tokens == 50 and res.data.usage.completion_tokens == 9
    request, body = server.requests[0], server.body()
    assert str(request.url) == "https://api.openai.com/v1/chat/completions"
    assert request.headers["authorization"] == f"Bearer {KEY}"
    assert body["messages"] == [
        {"role": "system", "content": USER[0].content},
        {"role": "user", "content": USER[1].content},
    ]
    assert body["max_completion_tokens"] == 900 and "max_tokens" not in body
    assert body["reasoning_effort"] == "low" and body["store"] is False
    assert "temperature" not in body
    wanted = body["response_format"]
    assert wanted["type"] == "json_schema" and wanted["json_schema"]["strict"] is True
    assert wanted["json_schema"]["name"] == "IntentClassification"
    props = wanted["json_schema"]["schema"]["properties"]
    assert "minimum" not in props["confidence"]


def test_a_local_server_needs_no_key_and_counts_as_local():
    server = Server((200, reply()))
    p = OpenAICompatibleProvider(
        model="m",
        base_url=LOCAL,
        environ={},
        transport=server.transport,
        send_temperature=True,
        output_limit_field="max_tokens",
        max_output_tokens=700,
    )
    assert p.info.is_local
    gw, _ = gateway(p, allow=False)
    assert gw.structured(USER, IntentClassification).ok
    body = server.body()
    assert "authorization" not in server.requests[0].headers
    assert body["temperature"] == 0.0 and body["max_tokens"] == 700
    assert "store" not in body and "max_completion_tokens" not in body


def test_a_remote_compatible_server_needs_key_https_and_the_open_gate():
    server = Server((200, reply("hi")))
    with pytest.raises(CADError):
        OpenAICompatibleProvider(model="m", base_url="http://gpu.example.com/v1")
    make = lambda env: OpenAICompatibleProvider(  # noqa: E731
        model="m",
        base_url="https://gpu.example.com/v1/",
        api_key_env="GPU_KEY",
        environ=env,
        transport=server.transport,
    )
    assert not make({}).info.is_local
    gw, _ = gateway(make({"GPU_KEY": KEY}), allow=False)
    assert gw.chat(USER).error.code == ErrorCode.PERMISSION_DENIED
    gw, _ = gateway(make({}))
    res = gw.chat(USER)
    assert res.error.details["reason"] == "not_configured"
    assert "GPU_KEY" in res.error.message and server.requests == []
    gw, _ = gateway(make({"GPU_KEY": KEY}))
    assert gw.chat(USER).ok
    assert str(server.requests[0].url) == "https://gpu.example.com/v1/chat/completions"


def test_json_object_mode_puts_the_schema_into_the_instructions():
    server = Server((200, reply()))
    p = OpenAICompatibleProvider(
        model="m",
        base_url=LOCAL,
        environ={},
        transport=server.transport,
        structured_output="json_object",
    )
    gw, _ = gateway(p)
    assert gw.structured(USER, IntentClassification).ok
    body = server.body()
    assert body["response_format"] == {"type": "json_object"}
    assert '"confidence"' in body["messages"][0]["content"]
    assert body["messages"][0]["content"].startswith(USER[0].content)


@pytest.mark.parametrize(
    "answer,reason",
    [
        (reply(None, refusal="I cannot help"), "model_refused"),
        (reply("", finish="content_filter"), "model_refused"),
        (reply('{"intent"', finish="length"), "output_truncated"),
    ],
)
def test_refused_and_truncated_answers(answer, reason):
    server = Server((200, answer))
    gw, _ = gateway(cloud(server))
    res = gw.structured(USER, IntentClassification)
    assert res.error.code == ErrorCode.LLM_OUTPUT_INVALID
    assert res.error.details["reason"] == reason and len(server.requests) == 1
    assert "I cannot help" not in res.model_dump_json()


def test_an_exhausted_account_is_not_retried_but_a_rate_limit_is():
    quota = {"error": {"code": "insufficient_quota", "message": f"key {KEY}"}}
    server = Server((429, quota))
    gw, sleeps = gateway(cloud(server))
    res = gw.chat(USER)
    assert not res.error.retryable and sleeps == [] and KEY not in res.model_dump_json()
    assert res.error.details["vendor_error"] == "insufficient_quota"
    server = Server((429, {"error": {"code": "rate_limit_exceeded"}}), (200, reply()))
    gw, sleeps = gateway(cloud(server))
    assert gw.chat(USER).ok and sleeps == [1.0]


@pytest.mark.parametrize("body", ["<html>", {"choices": []}, {"choices": [{}]}, [1]])
def test_an_unreadable_answer_is_an_error_not_a_crash(body):
    gw, _ = gateway(cloud(Server((200, body))))
    res = gw.structured(USER, IntentClassification)
    assert res.error.code == ErrorCode.LLM_UNAVAILABLE and not res.error.retryable


def test_images_need_the_vision_setting():
    image = ImagePart(media_type="image/jpeg", data=b"\xff\xd8\xff0000000")
    messages = [Message(role="user", content="look", images=(image,))]
    server = Server((200, reply("ok")))
    gw, _ = gateway(cloud(server))
    assert gw.chat(messages).error.code == ErrorCode.CAPABILITY_UNSUPPORTED
    gw, _ = gateway(cloud(server, vision=True))
    assert gw.chat(messages).ok and len(server.requests) == 1
    parts = server.body()["messages"][0]["content"]
    assert parts[0]["image_url"]["url"].startswith("data:image/jpeg;base64,")
