"""F57 spike, app side. Runs the real agent graph against an open FreeCAD window.

The model answers are scripted; the plan, the approval gate, the validation and the revision store
are the project's own. ``LiveAdapter`` draws in the window and leaves inspection, validation and
export to the headless ``FreeCADAdapter``, which reads the saved copy in a separate process.

    python docs/plan/spikes/F57/live_demo.py plate|box
"""

import json
import os
import socket
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(REPO), str(REPO / "tests" / "agent")]

from exec_support import FLAGSHIP, FLAGSHIP_ANSWERS, IDS, flagship_script  # noqa: E402
from langgraph.checkpoint.memory import InMemorySaver  # noqa: E402

from agent_core.audit import FileAuditSink  # noqa: E402
from agent_core.execution import ExecutionDeps  # noqa: E402
from agent_core.graph import (  # noqa: E402
    AgentDeps,
    build_graph,
    resume_approval,
    resume_request,
    start_request,
)
from cad_adapters.base import AdapterConfig  # noqa: E402
from cad_adapters.freecad import FreeCADAdapter  # noqa: E402
from cad_engine.executor.primitives import validate_params  # noqa: E402
from common.errors import ErrorCode  # noqa: E402
from common.results import ResultEnvelope, Warning  # noqa: E402
from llm_gateway import FakeProvider, LLMGateway  # noqa: E402
from storage.revisions import FilesystemRevisionStore  # noqa: E402

BOX = "Create a box with length 100 mm, width 60 mm and height 30 mm."


def box_script():
    values = {
        "length": (100, "length 100 mm"),
        "width": (60, "width 60 mm"),
        "height": (30, "height 30 mm"),
    }
    fields = [
        {"field": name, "value": value, "unit": "mm", "source_span": span}
        for name, (value, span) in values.items()
    ]
    return [
        {"intent": "create_box", "confidence": 0.9, "reason": "spike"},
        {"fields": fields},
    ]


class LiveAdapter(FreeCADAdapter):
    def __init__(self):
        super().__init__()
        self.sent = []

    def send(self, message, token=None):
        session = json.loads(Path(os.environ["LIVE_SESSION_FILE"]).read_text())
        body = {**message, "token": token or session["token"]}
        with socket.create_connection(("127.0.0.1", session["port"]), 60) as link:
            link.sendall((json.dumps(body) + "\n").encode())
            return json.loads(link.makefile().readline())

    def execute_operation(self, operation):
        path = self._executor._document_path(operation.target_name)
        path.parent.mkdir(parents=True, exist_ok=True)
        answer = self.send(
            {
                "operation": operation.operation,
                "params": validate_params(operation.operation, operation.params),
                "source": operation.source.name if operation.source else None,
                "target": operation.target_name,
                "save_to": str(path),
            }
        )
        self.sent.append(operation.operation)
        if not answer["ok"]:
            return ResultEnvelope.fail(ErrorCode(answer["code"]), answer["message"])
        warnings = [Warning(**w) for w in answer["warnings"]]
        return ResultEnvelope.ok_result(answer["data"], warnings=warnings)


def main(part):
    workspace = Path(tempfile.mkdtemp())
    adapter = LiveAdapter()
    opened = adapter.connect(
        AdapterConfig(workspace_root=str(workspace / "cad"), timeout_seconds=120)
    )
    if not opened.ok:
        raise SystemExit(opened.error)
    print("bad token      :", adapter.send({"operation": "add_pad"}, token="x")["code"])
    print("unknown command:", adapter.send({"operation": "exec"})["code"])
    execution = ExecutionDeps(
        adapter=adapter,
        store=FilesystemRevisionStore(workspace / "store"),
        audit=FileAuditSink(workspace / "audit.jsonl"),
        artifacts_dir=workspace / "artifacts",
    )
    script = flagship_script() if part == "plate" else box_script()
    deps = AgentDeps(gateway=LLMGateway(FakeProvider(script)), execution=execution)
    graph = build_graph(deps, InMemorySaver())
    result = start_request(
        graph, user_request=FLAGSHIP if part == "plate" else BOX, **IDS
    )
    if result.status == "needs_clarification":
        print("asked          :", [q["field"] for q in result.questions])
        result = resume_request(graph, result.request_id, FLAGSHIP_ANSWERS)
    print("before approval:", result.status, "| sent to FreeCAD:", adapter.sent)
    for step in result.plan["steps"]:
        print("  plan step    :", step["description"])
    done = resume_approval(graph, result.request_id, "approve")
    print("after approval :", done.status, "| sent to FreeCAD:", adapter.sent)
    if done.error:
        print("error          :", done.error)
    for report in (done.report or {}).get("validated", []):
        print(
            "validated      :",
            report["source"],
            report["status"],
            len(report["checks"]),
        )
    if done.revision:
        print(
            "revision       :",
            done.revision["number"],
            done.revision["validation_status"],
        )
    adapter.send({"operation": "_quit"})


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "plate")
