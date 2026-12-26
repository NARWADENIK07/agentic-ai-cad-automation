"""F36: the Anthropic Messages API provider, against a scripted server."""

from __future__ import annotations

import io
import logging

import httpx
import pytest
from llm_cloud_support import KEY, USER, Server, gateway

from agent_core.graph.nodes.classify import IntentClassification
from common.errors import CADError, ErrorCode
from common.logging import JsonFormatter, RedactionFilter
from llm_gateway import AnthropicProvider, ImagePart, Message

GOOD = '{"intent": "create_box", "confidence": 0.9, "reason": "a box"}'


def reply(text: str = GOOD, stop: str = "end_turn", **extra):
    content = [{"type": "thinking", "thinking": "", "signature": "s"}]
    if text:
        content.append({"type": "text", "text": text})
    return {
        "model": "claude-test-1",
        "content": content,
        "stop_reason": stop,
        "usage": {"input_tokens": 100, "output_tokens": 20},
        **extra,
    }


def provider(server: Server, **kw) -> AnthropicProvider:
    kw.setdefault("environ", {"ANTHROPIC_API_KEY": KEY})
    return AnthropicProvider(model="claude-test-1", transport=server.transport, **kw)


def test_request_and_answer_mapping():
    server = Server((200, reply()))
    gw, _ = gateway(provider(server, effort="low", max_output_tokens=2000))
    res = gw.structured(USER, IntentClassification)
    assert res.ok and res.data.value.intent == "create_box"
    assert res.data.usage.prompt_tokens == 100
    assert res.data.usage.completion_tokens == 20
    request, body = server.requests[0], server.body()
    assert str(request.url) == "https://api.anthropic.com/v1/messages"
    assert request.headers["x-api-key"] == KEY
    assert request.headers["anthropic-version"] == "2026-10-21"
    assert body["model"] == "claude-test-1" and body["max_tokens"] == 2000
    assert body["system"] == USER[0].content
    assert body["messages"] == [
        {"role": "user", "content": [{"type": "text", "text": USER[1].content}]}
    ]
    assert body["output_config"]["effort"] == "low"
    assert body["output_config"]["format"]["type"] == "json_schema"
    confidence = body["output_config"]["format"]["schema"]["properties"]["confidence"]
    assert "minimum" not in confidence
    assert not {"temperature", "top_p", "top_k", "thinking", "tools"} & set(body)


def test_free_text_call_sends_no_format():
    server = Server((200, reply("hello")))
    gw, _ = gateway(provider(server))
    assert gw.chat(USER).data.text == "hello"
    assert "output_config" not in server.body()


def test_a_wrong_answer_is_repaired_once():
    server = Server((200, reply('{"intent": 5}')), (200, reply()))
    gw, _ = gateway(provider(server))
    res = gw.structured(USER, IntentClassification)
    assert res.ok and res.data.repaired and res.data.usage.calls == 2
    assert [m["role"] for m in server.body(1)["messages"]] == [
        "user",
        "assistant",
        "user",
    ]


@pytest.mark.parametrize(
    "stop,reason",
    [
        ("refusal", "model_refused"),
        ("max_tokens", "output_truncated"),
        ("model_context_window_exceeded", "output_truncated"),
    ],
)
def test_refused_and_truncated_answers_fail_without_a_repair_call(stop, reason):
    server = Server((200, reply(stop=stop)))
    gw, sleeps = gateway(provider(server))
    res = gw.structured(USER, IntentClassification)
    assert res.error.code == ErrorCode.LLM_OUTPUT_INVALID and not res.error.retryable
    assert res.error.details["reason"] == reason
    assert res.error.details["usage"] == {
        "prompt_tokens": 100,
        "completion_tokens": 20,
    }
    assert len(server.requests) == 1 and sleeps == []


def test_schema_enforcement_failed_is_asked_again_once():
    bad = reply("", stop="schema_enforcement_failed")
    server = Server((200, bad), (200, reply()))
    gw, _ = gateway(provider(server))
    res = gw.structured(USER, IntentClassification)
    assert res.ok and res.data.repaired
    assert res.data.usage.calls == 2 and res.data.usage.prompt_tokens == 200
    assert server.body(0) == server.body(1)

    server = Server((200, bad), (200, bad))
    gw, _ = gateway(provider(server))
    res = gw.structured(USER, IntentClassification)
    assert res.error.details["reason"] == "schema_not_met" and not server.replies


@pytest.mark.parametrize("status", [408, 429, 500, 529])
def test_transient_statuses_are_retried(status):
    server = Server((status, {}), (200, reply()))
    gw, sleeps = gateway(provider(server))
    assert gw.structured(USER, IntentClassification).ok and sleeps == [1.0]


@pytest.mark.parametrize("header,waited", [("5", 5.0), ("900", 8.0), ("soon", 1.0)])
def test_retry_after_is_followed_up_to_the_limit(header, waited):
    server = Server((429, {}, {"retry-after": header}), (200, reply()))
    gw, sleeps = gateway(provider(server))
    assert gw.structured(USER, IntentClassification).ok and sleeps == [waited]


@pytest.mark.parametrize(
    "status,reason",
    [
        (400, "request_rejected"),
        (401, "key_refused"),
        (403, "key_refused"),
        (404, "model_not_found"),
    ],
)
def test_other_statuses_fail_at_once_and_never_quote_the_vendor(status, reason):
    error = {
        "error": {
            "type": "some_error",
            "message": f"bad SECRET-REQUEST with key {KEY}",
        }
    }
    server = Server((status, error))
    gw, sleeps = gateway(provider(server))
    res = gw.structured(USER, IntentClassification)
    assert res.error.code == ErrorCode.LLM_UNAVAILABLE and not res.error.retryable
    assert res.error.details["reason"] == reason
    assert res.error.details["vendor_error"] == "some_error"
    dumped = res.model_dump_json()
    assert KEY not in dumped and "SECRET-REQUEST" not in dumped
    assert len(server.requests) == 1 and sleeps == []


def test_connection_faults_are_transient():
    server = Server(httpx.ConnectError("x"), httpx.ReadTimeout("x"), (200, reply()))
    gw, sleeps = gateway(provider(server))
    assert gw.structured(USER, IntentClassification).ok and sleeps == [1.0, 2.0]


@pytest.mark.parametrize("body", ["<html>", {"content": "x"}, {}, [1]])
def test_an_unreadable_answer_is_an_error_not_a_crash(body):
    gw, _ = gateway(provider(Server((200, body))))
    res = gw.structured(USER, IntentClassification)
    assert res.error.code == ErrorCode.LLM_UNAVAILABLE and not res.error.retryable


def test_nothing_is_sent_while_the_gate_is_closed_or_the_key_is_missing():
    server = Server()
    gw, _ = gateway(provider(server), allow=False)
    assert gw.chat(USER).error.code == ErrorCode.PERMISSION_DENIED
    gw, _ = gateway(provider(server, environ={}))
    res = gw.chat(USER)
    assert res.error.details["reason"] == "not_configured"
    assert "ANTHROPIC_API_KEY" in res.error.message
    assert server.requests == []


def test_a_key_that_cannot_be_a_header_is_refused_without_showing_it():
    server = Server()
    gw, _ = gateway(provider(server, environ={"ANTHROPIC_API_KEY": "sk-ü\nX: 1"}))
    res = gw.chat(USER)
    assert res.error.details["reason"] == "key_unreadable"
    assert "sk-ü" not in res.model_dump_json() and server.requests == []


def test_images_need_the_vision_setting():
    image = ImagePart(media_type="image/png", data=b"\x89PNG0000")
    messages = [Message(role="user", content="look", images=(image,))]
    server = Server((200, reply("ok")))
    gw, _ = gateway(provider(server))
    assert gw.chat(messages).error.code == ErrorCode.CAPABILITY_UNSUPPORTED
    assert server.requests == []
    gw, _ = gateway(provider(server, vision=True))
    assert gw.chat(messages).ok
    block = server.body()["messages"][0]["content"][0]
    assert block["type"] == "image" and block["source"]["media_type"] == "image/png"


@pytest.mark.parametrize(
    "url", ["http://api.example.com", "ftp://x", "https://u:p@api.example.com", "x"]
)
def test_the_address_must_be_https_without_credentials(url):
    with pytest.raises(CADError) as exc:
        AnthropicProvider(model="m", base_url=url, environ={})
    assert exc.value.code == ErrorCode.INVALID_PARAMETERS


def test_a_proxy_on_this_machine_does_not_make_the_model_local():
    p = AnthropicProvider(model="m", base_url="http://localhost:9", environ={})
    assert not p.info.is_local


def test_redirects_are_not_followed():
    server = Server((307, "", {"location": "https://elsewhere.example/v1/messages"}))
    gw, _ = gateway(provider(server))
    assert not gw.chat(USER).ok and len(server.requests) == 1


def test_the_log_has_neither_key_nor_request():
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    handler.addFilter(RedactionFilter())
    logger = logging.getLogger("llm_gateway")
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    try:
        gw, _ = gateway(provider(Server((401, {}), (200, reply()))))
        gw.chat(USER)
        gw.chat(USER)
    finally:
        logger.removeHandler(handler)
    text = stream.getvalue()
    assert "llm call" in text and KEY not in text and "SECRET-REQUEST" not in text
