"""F08: real round trip against a running Ollama server. Skipped when none runs."""

from __future__ import annotations

import os

import httpx
import pytest
from pydantic import BaseModel

from llm_gateway import LLMGateway, Message, OllamaProvider

pytestmark = pytest.mark.ollama

BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")


class Answer(BaseModel):
    number: int


def _first_model() -> str | None:
    try:
        tags = httpx.get(f"{BASE_URL}/api/tags", timeout=2).json()
        names = [m["name"] for m in tags["models"] if "embed" not in m["name"]]
        return os.environ.get("OLLAMA_MODEL") or names[0]
    except (httpx.HTTPError, KeyError, IndexError, ValueError):
        return None


def test_real_round_trip():
    model = _first_model()
    if model is None:
        pytest.skip("no Ollama server with a model at " + BASE_URL)
    gw = LLMGateway(OllamaProvider(base_url=BASE_URL, model=model), timeout_seconds=120)
    res = gw.structured(
        [Message(role="user", content="Reply with JSON: the number 7.")], Answer
    )
    assert res.ok, res.error
    assert isinstance(res.data.value.number, int)
