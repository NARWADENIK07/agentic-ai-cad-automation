"""Plans of the real plan code for the tests of the web plan card (F39 step 4a). Test support, not product code.

The drafts were hand-written, not made by a model; the CAD system is simulated. ``python tests/agent/web_plans.py``
writes ``FILE`` again. ``test_web_plans.py`` fails when the file is not what the plan code makes.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path[:0] = [str(ROOT), str(ROOT / "tests" / "agent")]

from drafting_support import c, draft, v  # noqa: E402
from exec_support import FLAGSHIP, FLAGSHIP_ANSWERS, flagship_script  # noqa: E402
from part_talk_support import FLANGE, FLANGE_DRAFT, Talk, said  # noqa: E402
from step5a_support import PARTS  # noqa: E402

from agent_core.graph import resume_approval, resume_request  # noqa: E402
from agent_core.planning import ExecutionPlan, build_plan, plan_hash  # noqa: E402
from agent_core.planning.ir_builder import build_cad_ir  # noqa: E402
from agent_core.policy import decide_policy  # noqa: E402
from agent_core.requirements import Requirement  # noqa: E402
from cad_ir import parse_cad_ir  # noqa: E402
from cad_ir.translators.to_operations import translate_to_operations  # noqa: E402

FILE = ROOT / "apps" / "web" / "src" / "test" / "plans.json"
CROSSING = (
    "Block 80 mm long, 50 mm wide and 20 mm high. A 6 mm hole in the center of the front goes through. "
    "In the center of the top is an 8 mm hole, all the way through."
)
CROSSING_DRAFT = draft(
    "base:block f:hole t:hole",
    [
        v("base.length", 80, "80 mm long"), v("base.width", 50, "50 mm wide"), v("base.height", 20, "20 mm high"),
        v("f.diameter", 6, "6 mm hole"), v("t.diameter", 8, "8 mm hole"),
    ],
    [
        c("f.on", "front", "of the front"), c("f.position", "center", "in the center of the front"),
        c("f.extent", "through", "goes through"), c("t.on", "top", "of the top"),
        c("t.position", "center", "In the center of the top"), c("t.extent", "through", "all the way through"),
    ],
)  # fmt: skip


def _fixed(approval: dict[str, Any]) -> dict[str, Any]:
    """The random ids become fixed ones. Everything else is as the server sends it."""
    plan = json.loads(json.dumps(approval["plan"]))
    plan.update(plan_id="plan_test", request_id="req_test")
    for step in plan["steps"]:
        step["operation_id"] = f"op_{step['step']}"
    return {"plan": plan, "plan_hash": plan_hash(plan), "policy": approval["policy"]}


def _waiting(result: Any) -> dict[str, Any]:
    assert result.status == "awaiting_approval", (
        result.status,
        result.error,
        result.questions,
    )
    return _fixed(result.approval)


def _simple(folder: Path, intent: str, request: str, sizes: dict[str, tuple[float, str]]) -> dict[str, Any]:  # fmt: skip
    fields = [{"field": f, "value": n, "unit": "mm", "source_span": s} for f, (n, s) in sizes.items()]  # fmt: skip
    return _waiting(Talk(folder, [said(intent), {"fields": fields}]).start(request))


def _plate(folder: Path) -> dict[str, Any]:
    talk = Talk(folder, flagship_script())
    asked = talk.start(FLAGSHIP)
    return _waiting(resume_request(talk.graph, asked.request_id, FLAGSHIP_ANSWERS))


def _plate_with_an_assumed_value() -> dict[str, Any]:
    """The chat never assumes a value of a plate, so the offset is marked here, in the CAD-IR, before ``build_plan``."""
    sizes = {"plate_length": 120, "plate_width": 80, "plate_thickness": 10, "hole_count": 4, "hole_diameter": 8, "hole_edge_offset": 10}  # fmt: skip
    given = {
        f: Requirement(
            field=f, kind="count" if f == "hole_count" else "length", value=n,
            unit=None if f == "hole_count" else "mm", provenance="user", source="request", span=str(n),
        )
        for f, n in sizes.items()
    }  # fmt: skip
    given["hole_reference"] = Requirement(
        field="hole_reference", kind="enum", value="plate_edges", provenance="user", source="request", span="from the edges"
    )  # fmt: skip
    data = build_cad_ir("create_mounting_plate", given, document_name="plate").model_dump(mode="json")  # fmt: skip
    offset = next(p for p in data["parameters"] if p["id"] == "hole_edge_offset")
    offset.update(source="default", confirmed=False, critical=False)
    ir = parse_cad_ir(data)
    plan: ExecutionPlan = build_plan(
        ir, translate_to_operations(ir), request_id="req_test", intent="create_mounting_plate", document_name="plate"
    )  # fmt: skip
    policy = decide_policy(plan).model_dump(mode="json")
    return _fixed({"plan": plan.model_dump(mode="json"), "policy": policy})


def _assumed_flange(folder: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """Before and after the edit "bore 52 mm"."""
    talk = Talk(folder, [said(), FLANGE_DRAFT])
    first = talk.start(FLANGE)
    before = _waiting(first)
    edited = resume_approval(talk.graph, first.request_id, "edit", {"hole_2_diameter": "52 mm"})  # fmt: skip
    return before, _waiting(edited)


def plans(folder: Path) -> dict[str, Any]:
    """Name: what the server sends for the approval (plan, hash, policy)."""
    out = {
        name: _waiting(Talk(folder / name, [said(), part["draft"]]).start(part["request"]))
        for name, part in PARTS.items()
    }  # fmt: skip
    out["assumed_flange"], out["assumed_flange_edited"] = _assumed_flange(folder / "a")
    out["crossing_holes"] = _waiting(Talk(folder / "x", [said("create_box"), CROSSING_DRAFT]).start(CROSSING))  # fmt: skip
    out["plate"] = _plate(folder / "p")
    out["plate_assumed"] = _plate_with_an_assumed_value()
    out["box"] = _simple(
        folder / "b", "create_box", "Box 80 mm long, 50 mm wide and 20 mm high.",
        {"length": (80, "80 mm long"), "width": (50, "50 mm wide"), "height": (20, "20 mm high")},
    )  # fmt: skip
    out["cylinder"] = _simple(
        folder / "c", "create_cylinder", "Cylinder 30 mm in diameter and 60 mm high.",
        {"diameter": (30, "30 mm in diameter"), "height": (60, "60 mm high")},
    )  # fmt: skip
    return out


def text(found: Any, depth: int = 4, indent: str = "") -> str:
    """JSON with one value, step or expected size per line: short enough for ``scripts/check_growth.py``."""
    if depth == 0 or not isinstance(found, dict | list) or not found:
        return json.dumps(found, ensure_ascii=False)
    more = indent + " "
    if isinstance(found, dict):
        lines = [f"{json.dumps(k)}: {text(v, depth - 1, more)}" for k, v in found.items()]  # fmt: skip
    else:
        lines = [text(v, depth - 1, more) for v in found]
    start, end = "{}" if isinstance(found, dict) else "[]"
    body = ",\n".join(more + line for line in lines)
    return f"{start}\n{body}\n{indent}{end}" + ("" if indent else "\n")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as scratch:
        FILE.write_text(text(plans(Path(scratch))), encoding="utf-8")
