"""F39 step 5a: one reference part from its request to a measured file, compared with the sizes worked out by hand.

The drafts were hand-written, not made by a model. The same way is used with a simulated CAD system and with FreeCAD.
Lengths in mm, volumes in mm^3.
"""

from __future__ import annotations

import copy
import json
import math
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

from exec_support import IDS
from langgraph.checkpoint.memory import InMemorySaver
from part_talk_support import said

from agent_core.audit import FileAuditSink
from agent_core.execution import ExecutionDeps
from agent_core.graph import AgentDeps, build_graph, resume_approval, start_request
from cad_adapters.base import AdapterConfig
from llm_gateway import FakeProvider, LLMGateway
from storage.revisions import FilesystemRevisionStore
from storage.revisions.store import sha256_of

FOLDER = Path(__file__).resolve().parents[1] / "fixtures" / "reference_parts"
FILE, CHECKSUMS = FOLDER / "parts.json", FOLDER / "checksums.json"
PARTS: dict[str, dict[str, Any]] = json.loads(FILE.read_text(encoding="utf-8"))["parts"]
DRAFTS = "hand-written, not made by a model"
LENGTH = 0.01  # mm, the tolerance of the product (common/config.py)
_AXES = {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0), "Z": (0.0, 0.0, 1.0)}


# ---- by hand against measured ---------------------------------------------------------------------------
def _same_hole(hole: dict[str, Any], found: dict[str, Any]) -> bool:
    return (
        abs(found["diameter_mm"] - hole["diameter"]) <= LENGTH
        and abs(found["depth_mm"] - hole["depth"]) <= LENGTH
        and math.dist(found["axis"], _AXES[hole["axis"]]) <= 1e-6
        and all(
            abs(a - b) <= LENGTH
            for a, b in zip(found["center_mm"], hole["at"], strict=True)
        )  # fmt: skip
    )


def differences(body: dict[str, Any], hand: dict[str, Any]) -> list[str]:
    """What the inspection of a finished part says otherwise than the sizes by hand. Empty: everything is equal."""
    out = [
        f"{name}: by hand {want}, measured {got}"
        for name, want, got in zip(
            ("length", "width", "height"), hand["size"], body["bounding_box_mm"]["size"], strict=True
        )
        if abs(want - got) > LENGTH
    ]  # fmt: skip
    if abs(body["volume_mm3"] - hand["volume"]) > hand["volume_limit"]:
        out.append(f"volume: by hand {hand['volume']}, measured {body['volume_mm3']}, limit {hand['volume_limit']}")  # fmt: skip
    if body["solid_count"] != hand["solids"]:
        out.append(f"solids: by hand {hand['solids']}, measured {body['solid_count']}")
    free = list(body["holes"])
    if len(free) != len(hand["holes"]):
        out.append(f"number of holes: by hand {len(hand['holes'])}, measured {len(free)}")  # fmt: skip
    for hole in hand["holes"]:
        hit = next((f for f in free if _same_hole(hole, f)), None)
        if hit is None:
            out.append(f"hole: none measured like {hole}")
        else:
            free.remove(hit)
    return out + [f"hole: measured, but not by hand: {f}" for f in free]


def plan_differences(plan: dict[str, Any], hand: dict[str, Any]) -> list[str]:
    """What the plan of the chat code expects otherwise than the sizes by hand. A missing number counts."""
    size: dict[str, float | None] = {}
    body: dict[str, Any] = {"volume_mm3": math.nan, "solid_count": None, "holes": []}
    for e in plan["expectations"]:
        if e["type"].startswith("bbox_"):
            size[e["type"][-1]] = e["expected"]
        elif e["type"] == "volume":
            body["volume_mm3"] = e["expected"]
        elif e["type"] == "solid_count":
            body["solid_count"] = e["expected"]
        elif e["type"] == "hole_group":
            body["holes"] += [
                {"diameter_mm": e["expected"], "axis": _AXES[e["axis"]], "center_mm": h["at"], "depth_mm": h["depth"]}
                for h in e.get("holes", [])
            ]  # fmt: skip
    if None in (*size.values(), body["volume_mm3"]) or len(size) != 3:
        return ["the plan could not work out a size"]
    return differences({**body, "bounding_box_mm": {"size": [size[a] for a in "xyz"]}}, hand)  # fmt: skip


def body_of(hand: dict[str, Any]) -> dict[str, Any]:
    """The inspection that a part with exactly these sizes would give."""
    return {
        "solid_count": hand["solids"],
        "volume_mm3": hand["volume"],
        "bounding_box_mm": {"min": [0, 0, 0], "max": list(hand["size"]), "size": list(hand["size"])},
        "holes": [
            {"diameter_mm": h["diameter"], "center_mm": list(h["at"]), "axis": list(_AXES[h["axis"]]), "depth_mm": h["depth"]}
            for h in hand["holes"]
        ],
    }  # fmt: skip


def wrong_sizes(hand: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The sizes by hand, each time with one deliberate fault just above its limit."""
    out: dict[str, dict[str, Any]] = {}

    def fault(name: str) -> dict[str, Any]:
        out[name] = copy.deepcopy(hand)
        return out[name]

    for i, name in enumerate(("length", "width", "height")):
        fault(name)["size"][i] += 2 * LENGTH
    fault("volume")["volume"] += 2 * hand["volume_limit"]
    fault("solids")["solids"] += 1
    fault("one hole more")["holes"].append({"diameter": 5, "axis": "Z", "at": [1, 1, 0], "depth": 1})  # fmt: skip
    if hand["holes"]:
        fault("one hole less")["holes"].pop()
        fault("hole diameter")["holes"][-1]["diameter"] += 2 * LENGTH
        fault("hole place")["holes"][-1]["at"][1] += 2 * LENGTH
        fault("hole depth")["holes"][-1]["depth"] += 2 * LENGTH
        last = fault("hole axis")["holes"][-1]
        last["axis"] = "Y" if last["axis"] != "Y" else "Z"
    return out


# ---- the run --------------------------------------------------------------------------------------------------
Measure = Callable[[Path, Path], dict[str, Any]]


def run_part(
    name: str,
    folder: Path,
    adapter: Any,
    measure: Measure,
    before_approval: Callable[[dict[str, Any]], None] = lambda plan: None,
    *,
    released: bool = True,
) -> dict[str, Any]:
    """Request, draft, checks, plan, approval, CAD, validation, saved file, a measurement of its own. ``result.json`` is
    written in ``folder`` in every case. ``released``: the switch ``whole_parts``, on for this graph only."""
    part, hand = PARTS[name], PARTS[name]["by_hand"]
    found: dict[str, Any] = {
        "part": name, "ok": False, "drafts": DRAFTS, "problems": [], "plan_against_hand": None, "checks": {},
        "file_against_hand": None, "by_hand": hand, "measured": None, "saved_sha256": None, "wrong_sizes_found": {},
    }  # fmt: skip
    try:
        _run(found, part, hand, folder, adapter, measure, before_approval, released)
    except Exception as exc:
        found["problems"].append(f"{type(exc).__name__}: {exc}")
        raise
    finally:
        found["ok"] = not found["problems"]
        text = json.dumps(found, indent=1, ensure_ascii=False)
        (folder / "result.json").write_text(text, encoding="utf-8")
    return json.loads(text)


def _run(
    found: dict[str, Any], part: dict[str, Any], hand: dict[str, Any], folder: Path, adapter: Any, measure: Measure,
    before_approval: Callable[[dict[str, Any]], None], released: bool,
) -> None:  # fmt: skip
    problems = found["problems"]
    connected = adapter.connect(AdapterConfig(workspace_root=str(folder / "cad"), timeout_seconds=120))  # fmt: skip
    if not connected.ok:
        problems.append(f"The CAD system did not connect: {connected.error}")
        return
    store = FilesystemRevisionStore(folder / "store")
    execution = ExecutionDeps(
        adapter=adapter, store=store, audit=FileAuditSink(folder / "audit.jsonl"), artifacts_dir=folder / "artifacts"
    )  # fmt: skip
    gateway = LLMGateway(FakeProvider([said(), part["draft"]]))
    deps = AgentDeps(gateway=gateway, execution=execution, whole_parts=released)
    graph = build_graph(deps, InMemorySaver())

    asked = start_request(graph, user_request=part["request"], **IDS)
    if asked.status != "awaiting_approval":
        problems.append(f"No plan: {asked.status}, {asked.error}, {asked.questions}")
        return
    found["plan_hash"] = asked.approval["plan_hash"]
    found["plan_against_hand"] = plan_differences(asked.plan, hand)
    problems += [f"Plan, {d}" for d in found["plan_against_hand"]]
    if problems or asked.revision is not None:
        problems.append("Stopped before the approval. Nothing was built.")
        return
    before_approval(asked.plan)

    done = resume_approval(graph, asked.request_id, "approve")
    for source in (done.report or {}).get("validated", []):
        for check in source["checks"]:
            found["checks"][f"{source['source']}: {check['id']}"] = check["status"]
    problems += [f"Check {i}: {s}" for i, s in found["checks"].items() if s != "pass"]
    if done.status != "completed" or done.revision is None:
        problems.append(f"Not built: {done.status}, {done.error}")
        return
    file = store.revision_path(IDS["project_id"], done.plan["document_name"])
    if sha256_of(file) != done.revision["sha256"]:
        problems.append("The saved file does not have its stored checksum.")
        return
    found["saved_sha256"] = done.revision["sha256"]
    shutil.copy(file, folder / f"{found['part']}.FCStd")

    body = measure(file, folder / "measured")
    found["measured"] = {k: body[k] for k in ("bounding_box_mm", "volume_mm3", "solid_count", "holes")}  # fmt: skip
    found["file_against_hand"] = differences(body, hand)
    problems += [f"Saved file, {d}" for d in found["file_against_hand"]]
    for what, wrong in wrong_sizes(hand).items():
        found["wrong_sizes_found"][what] = bool(differences(body, wrong))
    problems += [f"A wrong size was not found: {w}" for w, hit in found["wrong_sizes_found"].items() if not hit]  # fmt: skip
