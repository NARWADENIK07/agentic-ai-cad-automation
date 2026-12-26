"""F36 (marker ``cloudllm``): one real request to the configured cloud model. Costs money, so only ``-m cloudllm`` runs it.

ANTHROPIC_API_KEY=... python -m pytest -m cloudllm -s
"""

from __future__ import annotations

import os

import pytest

from agent_core.eval.metrics import score
from agent_core.eval.runner import RecordingProvider, run_cases
from agent_core.eval.suites import load_suite
from llm_gateway import build_provider, load_providers_config

pytestmark = pytest.mark.cloudllm
CONFIG = load_providers_config()
CLOUD = [n for n, e in CONFIG.providers.items() if e.kind in ("anthropic", "openai")]


@pytest.mark.parametrize("name", CLOUD)
def test_a_complete_box_is_read(name):
    entry = CONFIG.providers[name]
    if not os.environ.get(entry.api_key_env or ""):
        pytest.skip(f"{entry.api_key_env} is not set")
    provider = RecordingProvider(
        build_provider(name, CONFIG),
        price=entry.price,
        max_cost_microusd=300_000,
        max_output_tokens=entry.max_output_tokens or 0,
    )
    case = next(c for c in load_suite("golden") if c.id == "box_complete")
    outcomes, complete = run_cases([case], provider, allow_external=True)
    print(f"\n{name}: {provider.spent_microusd} millionths of a dollar")
    assert complete and score(case, outcomes[0]).passed, outcomes[0]
