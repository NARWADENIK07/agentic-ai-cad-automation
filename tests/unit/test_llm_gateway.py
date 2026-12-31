"""F08: LLM gateway. No network, no model server."""

from __future__ import annotations

import io
import json
import logging
from pathlib import Path

import httpx
import pytest
from pydantic import BaseModel

from common.errors import CADError, ErrorCode
from common.logging import JsonFormatter, RedactionFilter
from llm_gateway import (
    AnthropicProvider,
    FakeProvider,
    LLMGateway,
    Message,
    OllamaProvider,
    OpenAIProvider,
    PrivacyPolicy,
    RetryPolicy,
    build_gateway,
    load_providers_config,
)
from llm_gateway.providers.fake import FakeProviderExhausted

USER = [Message(role="user", content="make a plate")]


class Plate(BaseModel):
    length_mm: float
    holes: int


def _gateway(provider, **kw):
    sleeps: list[float] = []
    kw.setdefault("retry", RetryPolicy(max_attempts=3, backoff_seconds=1.0))
    gw = LLMGateway(provider, sleep=sleeps.append, **kw)
    return gw, sleeps


def _transient():
    return CADError(ErrorCode.LLM_UNAVAILABLE, "down", retryable=True)


# ------------------------------------------------------------ structured output
def test_fake_returns_scripted_structured_output_validated_against_schema():
    fake = FakeProvider([{"length_mm": 120, "holes": 4}])
    gw, _ = _gateway(fake)
    res = gw.structured(USER, Plate)
    assert res.ok and isinstance(res.data.value, Plate)
    assert res.data.value.length_mm == 120 and not res.data.repaired
    assert fake.calls[0].json_schema == Plate.model_json_schema()
    assert fake.calls[0].messages == USER
    assert res.data.usage.calls == 1


def test_fenced_json_is_accepted():
    gw, _ = _gateway(FakeProvider(['```json\n{"length_mm": 1, "holes": 0}\n```']))
    assert gw.structured(USER, Plate).ok


def test_invalid_json_gets_exactly_one_repair_then_succeeds():
    fake = FakeProvider(["not json", {"length_mm": 5, "holes": 1}])
    gw, _ = _gateway(fake)
    res = gw.structured(USER, Plate)
    assert res.ok and res.data.repaired and len(fake.calls) == 2
    assert res.data.usage.calls == 2
    repair = fake.calls[1].messages
    assert repair[-2] == Message(role="assistant", content="not json")
    assert "not valid JSON" in repair[-1].content


def test_invalid_output_after_repair_is_llm_output_invalid():
    fake = FakeProvider(["nope", {"length_mm": "wide"}, {"length_mm": 1, "holes": 1}])
    gw, _ = _gateway(fake)
    res = gw.structured(USER, Plate)
    assert not res.ok and res.error.code == ErrorCode.LLM_OUTPUT_INVALID
    assert len(fake.calls) == 2  # never a third call
    assert fake.remaining == 1
    assert res.error.retryable is False
    assert res.error.details["attempts"] == 2


def test_repair_message_does_not_echo_bad_values():
    fake = FakeProvider(
        [{"length_mm": "SECRET-VALUE", "holes": 1}, {"length_mm": 1, "holes": 1}]
    )
    gw, _ = _gateway(fake)
    gw.structured(USER, Plate)
    assert "SECRET-VALUE" not in fake.calls[1].messages[-1].content.replace(
        fake.calls[1].messages[-2].content, ""
    )


# ---------------------------------------------------------------------- retries
def test_transient_errors_are_retried_with_doubling_backoff():
    fake = FakeProvider([_transient(), _transient(), "hello"])
    gw, sleeps = _gateway(fake)
    res = gw.chat(USER)
    assert res.ok and res.data.text == "hello"
    assert len(fake.calls) == 3 and sleeps == [1.0, 2.0]


def test_retries_are_bounded():
    fake = FakeProvider([_transient()] * 5)
    gw, sleeps = _gateway(fake)
    res = gw.chat(USER)
    assert (
        not res.ok
        and res.error.code == ErrorCode.LLM_UNAVAILABLE
        and res.error.retryable
    )
    assert len(fake.calls) == 3 and len(sleeps) == 2


def test_non_transient_errors_are_not_retried():
    fake = FakeProvider(
        [CADError(ErrorCode.LLM_UNAVAILABLE, "bad model", retryable=False), "x"]
    )
    gw, sleeps = _gateway(fake)
    res = gw.chat(USER)
    assert not res.ok and len(fake.calls) == 1 and sleeps == []


def test_invalid_output_is_not_a_transient_retry():
    fake = FakeProvider(["bad", "bad", "bad"])
    gw, sleeps = _gateway(fake)
    gw.structured(USER, Plate)
    assert sleeps == [] and len(fake.calls) == 2


def test_fake_exhausted_is_loud():
    gw, _ = _gateway(FakeProvider([]))
    with pytest.raises(FakeProviderExhausted):
        gw.chat(USER)


# ---------------------------------------------------------------- privacy gate
def test_non_local_provider_refused_when_policy_forbids_transfer():
    fake = FakeProvider(["x"], is_local=False)
    gw, _ = _gateway(fake)
    res = gw.chat(USER)
    assert not res.ok and res.error.code == ErrorCode.PERMISSION_DENIED
    assert fake.calls == []  # data never reached the provider
    assert not gw.structured(USER, Plate).ok and fake.calls == []


def test_non_local_provider_allowed_when_policy_allows():
    fake = FakeProvider(["x"], is_local=False)
    gw, _ = _gateway(fake, policy=PrivacyPolicy(allow_external_data_transfer=True))
    assert gw.chat(USER).ok


def test_local_provider_always_allowed():
    gw, _ = _gateway(FakeProvider(["x"], is_local=True))
    assert gw.chat(USER).ok


# ---------------------------------------------------------------------- ollama
def _ollama(handler, base_url="http://localhost:11434"):
    return OllamaProvider(
        base_url=base_url,
        model="m",
        transport=httpx.MockTransport(handler),
        context_size=4096,
    )


def test_ollama_request_and_response_shape():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "message": {"content": '{"length_mm": 1, "holes": 2}'},
                "prompt_eval_count": 7,
                "eval_count": 3,
            },
        )

    gw, _ = _gateway(_ollama(handler))
    res = gw.structured(USER, Plate)
    assert (
        res.ok
        and res.data.usage.prompt_tokens == 7
        and res.data.usage.completion_tokens == 3
    )
    assert seen["url"] == "http://localhost:11434/api/chat"
    assert seen["body"]["format"] == Plate.model_json_schema()
    assert seen["body"]["stream"] is False and seen["body"]["model"] == "m"
    assert seen["body"]["messages"] == [{"role": "user", "content": "make a plate"}]


def _sent_by_ollama(**settings) -> dict:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(json.loads(request.content))
        return httpx.Response(200, json={"message": {"content": "hi"}})

    provider = OllamaProvider(
        model="m",
        transport=httpx.MockTransport(handler),
        context_size=4096,
        **settings,
    )
    provider.chat(USER)
    return seen


def test_ollama_sends_what_it_always_sent_when_nothing_is_set():
    assert _sent_by_ollama() == {
        "model": "m",
        "messages": [{"role": "user", "content": "make a plate"}],
        "stream": False,
        "options": {"temperature": 0.0, "num_ctx": 4096},
    }


@pytest.mark.parametrize("think", [True, False])
def test_ollama_sends_seed_output_limit_and_thinking_when_they_are_set(think):
    sent = _sent_by_ollama(seed=0, max_output_tokens=4096, think=think)
    assert sent["options"] == {
        "temperature": 0.0,
        "num_ctx": 4096,
        "seed": 0,
        "num_predict": 4096,
    }
    assert sent["think"] is think


@pytest.mark.parametrize("status", [429, 500, 503])
def test_ollama_transient_http_status_is_retryable(status):
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(status)

    gw, sleeps = _gateway(_ollama(handler))
    res = gw.chat(USER)
    assert res.error.code == ErrorCode.LLM_UNAVAILABLE and len(calls) == 3


def test_ollama_client_error_is_not_retried():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(404, json={"error": "model not found"})

    gw, _ = _gateway(_ollama(handler))
    res = gw.chat(USER)
    assert not res.ok and not res.error.retryable and len(calls) == 1


def test_ollama_connection_error_is_transient_then_recovers():
    state = {"n": 0}

    def handler(request):
        state["n"] += 1
        if state["n"] == 1:
            raise httpx.ConnectError("refused")
        return httpx.Response(200, json={"message": {"content": "ok"}})

    gw, sleeps = _gateway(_ollama(handler))
    assert gw.chat(USER).data.text == "ok" and sleeps == [1.0]


def test_ollama_garbage_body_is_error_not_crash():
    gw, _ = _gateway(_ollama(lambda r: httpx.Response(200, text="<html>")))
    res = gw.chat(USER)
    assert not res.ok and res.error.code == ErrorCode.LLM_UNAVAILABLE


def test_ollama_is_local_only_for_loopback_hosts():
    assert OllamaProvider(model="m").info.is_local
    assert OllamaProvider(model="m", base_url="http://127.0.0.1:1").info.is_local
    remote = OllamaProvider(model="m", base_url="http://gpu.example.com:11434")
    assert not remote.info.is_local
    gw, _ = _gateway(remote)
    assert gw.chat(USER).error.code == ErrorCode.PERMISSION_DENIED


# ------------------------------------------------------------------ cloud stubs
@pytest.mark.parametrize(
    "cls,var",
    [(AnthropicProvider, "ANTHROPIC_API_KEY"), (OpenAIProvider, "OPENAI_API_KEY")],
)
def test_cloud_stub_without_key_says_not_configured(cls, var):
    provider = cls(model="m", environ={})
    assert not provider.info.is_local
    gw, _ = _gateway(provider, policy=PrivacyPolicy(allow_external_data_transfer=True))
    res = gw.chat(USER)
    assert res.error.code == ErrorCode.LLM_UNAVAILABLE and not res.error.retryable
    assert var in res.error.message and res.error.details["reason"] == "not_configured"


def test_cloud_provider_with_refused_key_does_not_leak_key():
    transport = httpx.MockTransport(lambda _: httpx.Response(401, json={}))
    provider = AnthropicProvider(
        model="m",
        environ={"ANTHROPIC_API_KEY": "sk-live-abcdef123456"},
        transport=transport,
    )
    gw, _ = _gateway(provider, policy=PrivacyPolicy(allow_external_data_transfer=True))
    res = gw.chat(USER)
    assert res.error.details["reason"] == "key_refused"
    assert "sk-live" not in res.model_dump_json()


# ----------------------------------------------------------------------- config
def test_shipped_config_loads_and_defaults_are_private():
    cfg = load_providers_config()
    assert cfg.default_provider in cfg.providers
    assert cfg.privacy.allow_external_data_transfer is False
    assert cfg.privacy.log_content is False


def test_build_gateway_default_is_local_ollama_and_env_selects_provider():
    gw = build_gateway(environ={})
    assert gw.provider.info.provider_id == "ollama" and gw.provider.info.is_local
    gw2 = build_gateway(environ={"CADSTUDIO_LLM_PROVIDER": "anthropic"})
    assert gw2.provider.info.provider_id == "anthropic"
    assert gw2.chat(USER).error.code == ErrorCode.PERMISSION_DENIED  # default policy


def test_config_rejects_secret_literals_and_unknown_provider(tmp_path: Path):
    bad = tmp_path / "p.yaml"
    bad.write_text(
        "default_provider: a\nproviders:\n  a: {kind: openai, model: m, api_key: sk-123}\n"
    )
    with pytest.raises(CADError) as exc:
        load_providers_config(bad)
    assert exc.value.code == ErrorCode.INVALID_PARAMETERS and "sk-123" not in str(
        exc.value.details
    )
    with pytest.raises(CADError):
        build_gateway(provider_name="nope", environ={})


# ----------------------------------------------------------------------- logging
def _capture():
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    handler.addFilter(RedactionFilter())
    logger = logging.getLogger("llm_gateway")
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    return logger, handler, stream


def test_prompts_are_not_logged_by_default():
    logger, handler, stream = _capture()
    try:
        gw, _ = _gateway(FakeProvider(["the answer"]))
        gw.chat([Message(role="user", content="confidential dimensions 123")])
    finally:
        logger.removeHandler(handler)
    out = stream.getvalue()
    assert "llm call" in out
    assert "confidential" not in out and "the answer" not in out


def test_logged_content_is_redacted_and_no_secret_appears():
    logger, handler, stream = _capture()
    secret = "sk-live-abcdef123456"
    try:
        gw, _ = _gateway(
            FakeProvider([f"echo Bearer tok.en-123 and {secret}"]),
            policy=PrivacyPolicy(log_content=True),
        )
        gw.chat([Message(role="user", content=f"my key is {secret}")])
    finally:
        logger.removeHandler(handler)
    out = stream.getvalue()
    assert "my key is" in out  # content logging works when enabled
    assert secret not in out and "tok.en-123" not in out and "[REDACTED]" in out
