"""F09 (optional, marker ``ollama``): pass rate of a real local model on the golden set.

Prints the rate and never fails the build because of it; it only needs a server.
Set OLLAMA_BASE_URL / OLLAMA_MODEL to choose them.
"""

from __future__ import annotations

import os

import httpx
import pytest
from agent_test_support import IDS, load_cases

from agent_core.graph import AgentDeps, build_graph, start_request
from llm_gateway import LLMGateway, OllamaProvider

pytestmark = pytest.mark.ollama
BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")


def _model() -> str | None:
    try:
        names = [
            m["name"]
            for m in httpx.get(f"{BASE_URL}/api/tags", timeout=2).json()["models"]
        ]
        names = [n for n in names if "embed" not in n]
        return os.environ.get("OLLAMA_MODEL") or names[0]
    except (httpx.HTTPError, KeyError, IndexError, ValueError):
        return None


def test_print_pass_rate_on_the_golden_set(capsys):
    model = _model()
    if model is None:
        pytest.skip("no Ollama server with a model at " + BASE_URL)
    graph = build_graph(
        AgentDeps(
            gateway=LLMGateway(
                OllamaProvider(base_url=BASE_URL, model=model), timeout_seconds=180
            )
        )
    )
    passed, lines = 0, []
    cases = load_cases()
    for case in cases:
        result = start_request(
            graph,
            user_request=case["request"],
            attachments=case.get("attachments"),
            **IDS,
        )
        exp = case["expect"]
        ok = result.status == exp["status"] and (
            "missing" not in exp
            or sorted(m["field"] for m in result.missing_information)
            == sorted(exp["missing"])
        )
        passed += ok
        lines.append(
            f"{'PASS' if ok else 'FAIL'} {case['id']} (status={result.status})"
        )
    with capsys.disabled():
        print(
            f"\nF09 golden set with {model}: {passed}/{len(cases)} passed ({100 * passed // len(cases)}%)"
        )
        print("\n".join(lines))
