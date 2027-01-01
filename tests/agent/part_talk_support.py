"""F39 step 3: a conversation about a whole part, with a scripted model."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from drafting_support import c, draft, v
from exec_support import IDS, Env
from langgraph.checkpoint.memory import InMemorySaver

from agent_core.graph import AgentDeps, build_graph, start_request

ANSWERS = Path(__file__).parents[1] / "fixtures" / "part_drafts" / "practice_qwen3_14b_v6.json"  # fmt: skip
FLANGE = "Flange 120 mm in diameter and 15 mm thick with a 50 mm bore and six 9 mm holes on a 90 mm bolt circle."
FLANGE_DRAFT = draft(
    "base:disc bore:hole bolts:hole_circle",
    [
        v("base.diameter", 120, "120 mm in diameter"),
        v("base.height", 15, "15 mm thick"),
        v("bore.diameter", 50, "50 mm bore"),
        v("bolts.count", 6, "six 9 mm holes", None),
        v("bolts.diameter", 9, "9 mm holes"),
        v("bolts.circle_diameter", 90, "90 mm bolt circle"),
    ],
)
THIN = (
    "Flange 120 mm in diameter with a 50 mm bore in the center that goes right through."
)
THIN_DRAFT = draft(
    "base:disc bore:hole",
    [v("base.diameter", 120, "120 mm in diameter"), v("bore.diameter", 50, "50 mm bore")],
    [c("bore.position", "center", "in the center"), c("bore.extent", "through", "goes right through")],
)  # fmt: skip


def said(intent: str = "unsupported", confidence: float = 0.9) -> dict[str, Any]:
    return {"intent": intent, "confidence": confidence, "reason": "test"}


def recorded() -> dict[str, list[str]]:
    return json.loads(ANSWERS.read_text(encoding="utf-8"))["answers"]


class Talk:
    """The graph with the release switch ``whole_parts`` on, unless a test says otherwise."""

    def __init__(self, tmp_path: Path, script: list[Any], *, released: bool = True, saver: Any = None, **kw: Any) -> None:  # fmt: skip
        self.env = Env(tmp_path, script=script, **kw)
        d = self.env.deps
        extra = {"whole_parts": True} if released else {}
        self.deps = AgentDeps(gateway=d.gateway, execution=d.execution, knowledge=d.knowledge, **extra)  # fmt: skip
        self.saver = saver or InMemorySaver()
        self.graph = build_graph(self.deps, self.saver)

    def start(self, request: str, **kw: Any) -> Any:
        return start_request(self.graph, user_request=request, **IDS, **kw)

    @property
    def sent(self) -> list[Any]:
        return [m for call in self.env.provider.calls for m in call.messages]


def asked(result: Any) -> set[str]:
    return {q["field"] for q in result.questions}


def question(result: Any, field: str) -> dict[str, Any]:
    return next(q for q in result.questions if q["field"] == field)
