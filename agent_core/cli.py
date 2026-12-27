"""Command line for the agent (F10): request -> clarifications -> plan -> approve -> run -> report.

    python -m agent_core.cli --adapter freecad --workspace output/agent --project proj_demo
    python -m agent_core.cli --adapter mock            # no CAD needed; results are simulated

Each request: type it, answer the questions it asks (``cancel`` stops), read the plan,
then answer ``approve``, ``reject`` or ``edit``. For ``edit`` give ``field=value`` pairs
separated by ``;`` (for example ``hole_edge_offset=15 mm``). Empty input or ``quit`` ends
the session. Nothing runs before ``approve``.

With ``--drawing FILE`` (PDF, PNG or JPEG) the first request is built from that drawing (F25). The drawing is
read by code, shown item by item with its place on the sheet, and every critical or uncertain value must be
confirmed: ``a`` accept, ``r`` reject, ``c 125`` correct to 125 mm, optionally ``f=plate_length`` to set the
role. ``cancel`` stops. The drawing's text is never sent to the model, and nothing runs before ``approve``.

The model comes from ``configs/model_providers.yaml`` (a local Ollama by default).
Adapters are loaded by name at run time, so this package never imports a CAD adapter.
"""

from __future__ import annotations

import argparse
import importlib
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver

from agent_core.audit import FileAuditSink
from agent_core.execution import ExecutionDeps
from agent_core.execution.report import render_report
from agent_core.graph import (
    AgentDeps,
    AgentResult,
    build_graph,
    resume_approval,
    resume_request,
    start_request,
)
from cad_adapters.base import AdapterConfig, CADAdapter
from common.ids import IdPrefix, new_id
from llm_gateway import LLMGateway, build_gateway
from storage.revisions import FilesystemRevisionStore

# adapter id -> (module, class). Loaded lazily by name: agent code never imports an adapter.
ADAPTERS = {
    "freecad": ("cad_adapters.freecad", "FreeCADAdapter"),
    "freecad_live": ("cad_adapters.freecad_live", "FreeCADLiveAdapter"),
    "mock": ("cad_adapters.mock", "MockAdapter"),
}
InputFn = Callable[[str], str]
PrintFn = Callable[[str], None]


def load_adapter(adapter_id: str) -> CADAdapter:
    if adapter_id not in ADAPTERS:
        raise SystemExit(
            f"Unknown adapter {adapter_id!r}. Choose one of: {', '.join(sorted(ADAPTERS))}."
        )
    module, cls = ADAPTERS[adapter_id]
    return getattr(importlib.import_module(module), cls)()


def build_runtime(
    *,
    adapter: CADAdapter,
    workspace: Path,
    gateway: LLMGateway,
    auto_run_low_risk: bool = False,
    actor: str = "usr_cli",
) -> tuple[Any, ExecutionDeps]:
    """Connect the adapter and wire the graph. Raises ``SystemExit`` if the CAD cannot be reached."""
    connected = adapter.connect(
        AdapterConfig(workspace_root=str(workspace / "cad"), timeout_seconds=120)
    )
    if not connected.ok:
        message = connected.error.message if connected.error else "unknown error"
        raise SystemExit(f"Could not connect to the CAD adapter: {message}")
    execution = ExecutionDeps(
        adapter=adapter,
        store=FilesystemRevisionStore(workspace / "store"),
        audit=FileAuditSink(workspace / "audit" / "events.jsonl"),
        artifacts_dir=workspace / "artifacts",
        actor=actor,
        auto_run_low_risk=auto_run_low_risk,
    )
    return build_graph(
        AgentDeps(gateway=gateway, execution=execution), InMemorySaver()
    ), execution


def render_plan(approval: dict[str, Any]) -> str:
    plan = approval["plan"]
    lines = [
        f"PLAN {plan['plan_id']}  risk: {plan['risk']}  hash: {approval['plan_hash'][:12]}",
        plan["summary"],
        "Parameters:",
    ]
    for p in plan["parameters"]:
        value = "unknown" if p["value"] is None else f"{p['value']:g} {p['unit']}"
        lines.append(
            f"  - {p['name']}: {value} ({p['source']}{'' if p['confirmed'] else ', NOT confirmed'})"
        )
    lines.append("Steps:")
    lines += [f"  {s['step'] + 1}. {s['description']}" for s in plan["steps"]]
    lines.append("Expected:")
    lines += [f"  - {x}" for x in plan["expected_outputs"]]
    for title, key in (("Assumptions", "assumptions"), ("Limitations", "limitations")):
        if plan[key]:
            lines += [f"{title}:"] + [f"  - {x}" for x in plan[key]]
    for reason in (approval.get("policy") or {}).get("reasons", []):
        lines.append(f"Policy: {reason}")
    return "\n".join(lines)


def _parse_edits(text: str) -> dict[str, str]:
    pairs = (part.split("=", 1) for part in text.split(";") if "=" in part)
    return {k.strip(): v.strip() for k, v in pairs if k.strip()}


def render_drawing(payload: dict[str, Any]) -> str:
    """The interpretation next to where each value sits on the source sheet."""
    src = payload["source"]
    lines = [
        f"DRAWING {src['name']}  sha256 {src['sha256'][:12]}  pages {src['pages']}  unit {src['unit'] or 'unknown'}"
    ]
    lines += [f"Note: {n}" for n in payload.get("notes", [])]
    if payload.get("notice"):
        lines.append(f"Refused: {payload['notice']}")
    lines.append("Items to confirm (page x%, y% = place on the sheet):")
    for p in payload["pending"]:
        item = next(i for i in payload["items"] if i["id"] == p["item_id"])
        value = "no value" if p["value_mm"] is None else f"{p['value_mm']:g} mm"
        role = p["field"] or "no role"
        why = f"  [{', '.join(p['reasons'])}]" if p["reasons"] else ""
        lines.append(
            f"  {p['item_id']}: {item['raw_text']!r} -> {p['kind']} {value}, {role}; page {item['page']} "
            f"x {item['x'] * 100:.0f}% y {item['y'] * 100:.0f}%; {item['source']} conf {item['confidence']:.2f}; "
            f"{p['status']}{why}"
        )
        for c in p["candidates"]:
            lines.append(f"      or: {c['kind']} {c['value_mm']:g} mm")
    return "\n".join(lines)


def _parse_decision(text: str, item_id: str) -> dict[str, Any] | None:
    """``a`` | ``r`` | ``c <mm>``, each optionally followed by ``f=<field>`` and ``k=<kind>``; None if not understood."""
    parts = text.split()
    if not parts:
        return None
    extras = dict(p.split("=", 1) for p in parts[1:] if "=" in p)
    out: dict[str, Any] = {"item_id": item_id}
    if parts[0].lower() in ("a", "accept"):
        out["action"] = "accept"
    elif parts[0].lower() in ("r", "reject"):
        out["action"] = "reject"
    elif parts[0].lower() in ("c", "correct") and len(parts) > 1:
        try:
            out["value_mm"] = float(parts[1])
        except ValueError:
            return None
        out["action"] = "correct"
    else:
        return None
    if "f" in extras:
        out["field"] = extras["f"]
    if "k" in extras:
        out["kind"] = extras["k"]
    return out


def _ask_unit(payload: dict[str, Any], ask: InputFn, say: PrintFn) -> str | None:
    """When the sheet gave no unit, ask once: ``mm``, ``in`` or Enter to leave it (values then need a correction each)."""
    if payload["source"]["unit"] is not None:
        return None
    while True:
        reply = (
            ask(
                "The drawing does not state its unit. mm / in / Enter to leave unknown > "
            )
            .strip()
            .lower()
        )
        if reply in ("mm", "in"):
            return reply
        if reply == "cancel":
            return "cancel"
        if reply == "":
            return None
        say("Type mm, in, or press Enter.")


def _ask_confirmations(
    payload: dict[str, Any], ask: InputFn, say: PrintFn
) -> list[dict[str, Any]] | None:
    """One decision per pending item; None when the person cancels."""
    say(render_drawing(payload))
    decisions: list[dict[str, Any]] = []
    for p in payload["pending"]:
        while True:
            reply = ask(
                f"{p['item_id']} a=accept r=reject c <mm>=correct (f=<field>) > "
            ).strip()
            if reply.lower() == "cancel":
                return None
            decision = _parse_decision(reply, p["item_id"])
            if decision is not None:
                decisions.append(decision)
                break
            say("Not understood. Type a, r, or c <mm>.")
    return decisions


def _drive(graph: Any, result: AgentResult, ask: InputFn, say: PrintFn) -> AgentResult:
    """Answer questions and approvals until the request ends."""
    unit_asked: set[str] = set()
    while result.paused:
        if result.drawing_confirmation is not None:
            if (
                result.request_id not in unit_asked
                and result.drawing_confirmation["source"]["unit"] is None
            ):
                unit_asked.add(result.request_id)
                unit = _ask_unit(result.drawing_confirmation, ask, say)
                if unit == "cancel":
                    return resume_request(graph, result.request_id, None)
                if unit:  # the sheet unit is stated: read the items again with it, then show them
                    result = resume_request(
                        graph,
                        result.request_id,
                        None,
                        confirmations=[],
                        drawing_unit=unit,
                    )
                    continue
            decisions = _ask_confirmations(result.drawing_confirmation, ask, say)
            if decisions is None:
                return resume_request(graph, result.request_id, None)
            result = resume_request(
                graph, result.request_id, None, confirmations=decisions
            )
            continue
        if result.approval is not None:
            say(render_plan(result.approval))
            choice = ask("approve / reject / edit > ").strip().lower()
            if choice == "edit":
                edits = _parse_edits(ask("change (field=value; ...) > "))
                result = resume_approval(graph, result.request_id, "edit", edits)
            else:
                result = resume_approval(
                    graph,
                    result.request_id,
                    "approve" if choice == "approve" else "reject",
                )
            continue
        answers: dict[str, str] = {}
        for q in result.questions:
            hint = f" [{', '.join(q['choices'])}]" if q.get("choices") else ""
            reply = ask(f"? {q['question']}{hint} > ").strip()
            if reply.lower() == "cancel":
                return resume_request(graph, result.request_id, None)
            answers[q["field"]] = reply
        result = resume_request(graph, result.request_id, answers)
    return result


def run_session(
    graph: Any,
    *,
    ask: InputFn = input,
    say: PrintFn = print,
    user_id: str = "usr_cli",
    project_id: str = "proj_cli",
    drawing: dict[str, Any] | None = None,
) -> list[AgentResult]:
    """Interactive loop. Returns every finished request (used by tests). ``drawing`` belongs to the first request."""
    finished: list[AgentResult] = []
    conversation = new_id(IdPrefix.CONVERSATION)
    while True:
        try:
            text = ask("request > ").strip()
        except EOFError:
            break
        if not text or text.lower() in {"quit", "exit"}:
            break
        result = start_request(
            graph,
            user_request=text,
            user_id=user_id,
            project_id=project_id,
            conversation_id=conversation,
            drawing=drawing,
        )
        drawing = None
        result = _drive(graph, result, ask, say)
        finished.append(result)
        if result.report:
            say(render_report(result.report))
        elif result.error:
            say(f"Stopped: {result.error['code']}: {result.error['message']}")
        else:
            say(f"Request ended with status {result.status}.")
    return finished


def _load_drawing(path: Path, vision_gateway: LLMGateway | None) -> dict[str, Any]:
    """Read ``path`` into an interpretation dump, or exit with a plain message."""
    from agent_core.drawing_vision import make_vision_proposer
    from common.errors import CADError
    from engineering.drawing_intake.service import read_drawing

    try:
        data = path.read_bytes()
        proposer = (
            make_vision_proposer(vision_gateway) if vision_gateway is not None else None
        )
        return read_drawing(data, name=path.name, proposer=proposer).model_dump(
            mode="json"
        )
    except OSError as exc:
        raise SystemExit(f"Could not read {path}: {exc.strerror}") from exc
    except CADError as exc:
        raise SystemExit(
            f"The drawing was not read: {exc.message} ({exc.details.get('reason', exc.code.value)})"
        ) from exc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m agent_core.cli", description=__doc__.split("\n\n")[0]
    )
    parser.add_argument("--adapter", default="freecad", choices=sorted(ADAPTERS))
    parser.add_argument("--workspace", type=Path, default=Path("output/agent"))
    parser.add_argument(
        "--project", default="proj_cli", help="project name (letters, digits, _ and -)"
    )
    parser.add_argument(
        "--provider", default=None, help="provider name from the providers config"
    )
    parser.add_argument("--providers-config", type=Path, default=None)
    parser.add_argument(
        "--drawing",
        type=Path,
        default=None,
        help="PDF, PNG or JPEG drawing for the first request (F25)",
    )
    parser.add_argument(
        "--vision",
        action="store_true",
        help="let the model propose roles from a PNG/JPEG drawing",
    )
    parser.add_argument(
        "--auto-run-low-risk",
        action="store_true",
        help="skip approval for low-risk plans (C12)",
    )
    args = parser.parse_args(argv)
    gateway = build_gateway(args.providers_config, provider_name=args.provider)
    graph, _ = build_runtime(
        adapter=load_adapter(args.adapter),
        workspace=args.workspace.resolve(),
        gateway=gateway,
        auto_run_low_risk=args.auto_run_low_risk,
    )
    drawing = (
        _load_drawing(args.drawing, gateway if args.vision else None)
        if args.drawing
        else None
    )
    run_session(graph, project_id=args.project, drawing=drawing)
    return 0


if __name__ == "__main__":
    sys.exit(main())
