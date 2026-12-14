"""Helpers shared by the F09 agent tests."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from agent_core.graph import AgentDeps, build_graph, sqlite_checkpointer
from llm_gateway import FakeProvider, LLMGateway

GOLDEN = Path(__file__).parent / "golden" / "requests.yaml"
IDS = {"user_id": "usr_test", "project_id": "proj_test", "conversation_id": "conv_test"}


def load_cases() -> list[dict[str, Any]]:
    return yaml.safe_load(GOLDEN.read_text(encoding="utf-8"))["cases"]


def make_graph(provider: FakeProvider, checkpoint_db: Path | None = None):
    saver = sqlite_checkpointer(checkpoint_db) if checkpoint_db else None
    return build_graph(AgentDeps(gateway=LLMGateway(provider)), saver)


def script_for(case: dict[str, Any]) -> list[Any]:
    llm = case["llm"]
    return [llm["classify"], *([llm["extract"]] if "extract" in llm else [])]
