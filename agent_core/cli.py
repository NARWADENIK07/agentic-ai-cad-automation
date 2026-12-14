"""Command line for the agent (F10): request -> clarifications -> plan -> approve -> run -> report.

    python -m agent_core.cli --adapter freecad --workspace output/agent --project proj_demo
    python -m agent_core.cli --adapter mock            # no CAD needed; results are simulated

Each request: type it, answer the questions it asks (``cancel`` stops), read the plan,
then answer ``approve``, ``reject`` or ``edit``. For ``edit`` give ``field=value`` pairs
separated by ``;`` (for example ``hole_edge_offset=15 mm``). Empty input or ``quit`` ends
the session. Nothing runs before ``approve``.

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
from agent_core.graph import AgentDeps, AgentResult, build_graph, resume_approval, resume_request, start_request
from cad_adapters.base import AdapterConfig, CADAdapter
from common.ids import IdPrefix, new_id
from llm_gateway import LLMGateway, build_gateway
from storage.revisions import FilesystemRevisionStore

# adapter id -> (module, class). Loaded lazily by name: agent code never imports an adapter.
ADAPTERS = {"freecad": ("cad_adapters.freecad", "FreeCADAdapter"), "mock": ("cad_adapters.mock", "MockAdapter")}
InputFn = Callable[[str], str]
PrintFn = Callable[[str], None]


def load_adapter(adapter_id: str) -> CADAdapter:
    if adapter_id not in ADAPTERS:
        raise SystemExit(f"Unknown adapter {adapter_id!r}. Choose one of: {', '.join(sorted(ADAPTERS))}.")
    module, cls = ADAPTERS[adapter_id]
    return getattr(importlib.import_module(module), cls)()


def build_runtime(
    *, adapter: CADAdapter, workspace: Path, gateway: LLMGateway, auto_run_low_risk: bool = False, actor: str = "usr_cli"
) -> tuple[Any, ExecutionDeps]:
    """Connect the adapter and wire the graph. Raises ``SystemExit`` if the CAD cannot be reached."""
    connected = adapter.connect(AdapterConfig(workspace_root=str(workspace / "cad"), timeout_seconds=120))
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
    return build_graph(AgentDeps(gateway=gateway, execution=execution), InMemorySaver()), execution


def render_plan(approval: dict[str, Any]) -> str:
    plan = approval["plan"]
    lines = [f"PLAN {plan['plan_id']}  risk: {plan['risk']}  hash: {approval['plan_hash'][:12]}", plan["summary"], "Parameters:"]
    for p in plan["parameters"]:
        value = "unknown" if p["value"] is None else f"{p['value']:g} {p['unit']}"
        lines.append(f"  - {p['name']}: {value} ({p['source']}{'' if p['confirmed'] else ', NOT confirmed'})")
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


def _drive(graph: Any, result: AgentResult, ask: InputFn, say: PrintFn) -> AgentResult:
    """Answer questions and approvals until the request ends."""
    while result.paused:
        if result.approval is not None:
            say(render_plan(result.approval))
            choice = ask("approve / reject / edit > ").strip().lower()
            if choice == "edit":
                edits = _parse_edits(ask("change (field=value; ...) > "))
                result = resume_approval(graph, result.request_id, "edit", edits)
            else:
                result = resume_approval(graph, result.request_id, "approve" if choice == "approve" else "reject")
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


def run_session(graph: Any, *, ask: InputFn = input, say: PrintFn = print, user_id: str = "usr_cli",
                project_id: str = "proj_cli") -> list[AgentResult]:
    """Interactive loop. Returns every finished request (used by tests)."""
    finished: list[AgentResult] = []
    conversation = new_id(IdPrefix.CONVERSATION)
    while True:
        try:
            text = ask("request > ").strip()
        except EOFError:
            break
        if not text or text.lower() in {"quit", "exit"}:
            break
        result = start_request(graph, user_request=text, user_id=user_id, project_id=project_id, conversation_id=conversation)
        result = _drive(graph, result, ask, say)
        finished.append(result)
        if result.report:
            say(render_report(result.report))
        elif result.error:
            say(f"Stopped: {result.error['code']}: {result.error['message']}")
        else:
            say(f"Request ended with status {result.status}.")
    return finished


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m agent_core.cli", description=__doc__.split("\n\n")[0])
    parser.add_argument("--adapter", default="freecad", choices=sorted(ADAPTERS))
    parser.add_argument("--workspace", type=Path, default=Path("output/agent"))
    parser.add_argument("--project", default="proj_cli", help="project name (letters, digits, _ and -)")
    parser.add_argument("--provider", default=None, help="provider name from the providers config")
    parser.add_argument("--providers-config", type=Path, default=None)
    parser.add_argument("--auto-run-low-risk", action="store_true", help="skip approval for low-risk plans (C12)")
    args = parser.parse_args(argv)
    gateway = build_gateway(args.providers_config, provider_name=args.provider)
    graph, _ = build_runtime(
        adapter=load_adapter(args.adapter), workspace=args.workspace.resolve(), gateway=gateway,
        auto_run_low_risk=args.auto_run_low_risk,
    )
    run_session(graph, project_id=args.project)
    return 0


if __name__ == "__main__":
    sys.exit(main())
