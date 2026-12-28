"""Export a workflow run as a standalone FreeCAD macro (F27). Output only: the app never runs or stores it for running.

The macro is made from three fixed parts, so the same input always gives the same bytes:

1. a header (workflow name, content hash, the resolved values, honest limits);
2. the functions of the package ``cad_engine/runtime/cad_runtime`` that the chosen operations need, copied **verbatim** by
   source text (found by static analysis of names, never imported or executed here), so the macro builds geometry with
   the same code the app uses;
3. a fixed driver and the resolved, schema-validated parameters as a JSON literal.
"""

from __future__ import annotations

import ast
import json
from collections.abc import Mapping
from typing import Any

from automation_engine.workflows.build import resolve_values
from automation_engine.workflows.io import content_hash
from automation_engine.workflows.models import WorkflowDefinition
from automation_engine.workflows.refs import resolve
from cad_engine.executor.primitives import validate_params
from cad_engine.executor.runtime_files import (
    PACKAGE_NAME,
    RUNTIME_SCRIPT,
    runtime_digest,
)
from common.errors import CADError, ErrorCode

PACKAGE = RUNTIME_SCRIPT.parent / PACKAGE_NAME

_DRIVER = """
# ---------------------------------------------------------------- driver (fixed text)
OUTPUT_FILE = os.path.join(os.path.expanduser("~"), "%(output)s")
STEPS = json.loads(%(steps)s)


def main():
    import FreeCAD as App

    if os.path.exists(OUTPUT_FILE):
        print("Refusing to overwrite " + OUTPUT_FILE)
        return
    ctx = {"warnings": [], "workspace": os.path.dirname(OUTPUT_FILE), "linear_tol": DEFAULT_LINEAR_TOL_MM,
           "volume_rel": DEFAULT_VOLUME_REL_TOL}
    doc = App.newDocument("Part")
    for number, step in enumerate(STEPS):
        name, params = step["operation"], step["params"]
        try:
            if name in HANDLERS:
                obj, expectation = HANDLERS[name](doc, params)
                doc.recompute()
                report = validate_object(doc, obj, expectation, ctx["linear_tol"], ctx["volume_rel"])
                if report["status"] != "pass":
                    print("Step %%d (%%s) failed validation" %% (number, name))
                    return
            else:
                MODEL_HANDLERS[name](App, doc, params, ctx)
        except Exception as exc:  # report and stop; nothing is saved
            print("Step %%d (%%s) failed: %%s" %% (number, name, exc))
            return
    doc.saveAs(OUTPUT_FILE)
    print("Saved " + OUTPUT_FILE)
    for item in doc.Objects:
        if hasattr(item, "Shape") and item.Shape.Solids and item.TypeId in ("PartDesign::Body", "Part::Box", "Part::Cylinder", "Part::Sphere", "Part::Cone"):
            print("RESULT " + json.dumps({"object": item.Name, "volume_mm3": item.Shape.Volume}))


main()
"""


def _top_level(tree: ast.Module, text: str) -> list[tuple[str, ast.stmt, str]]:
    out: list[tuple[str, ast.stmt, str]] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            names = [node.name]
        elif isinstance(node, ast.Assign):
            names = [t.id for t in node.targets if isinstance(t, ast.Name)]
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names = [node.target.id]
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            names = ["<import>"]
        else:
            continue
        segment = ast.get_source_segment(text, node)
        if segment is not None:
            out.append((names[0], node, segment))
    return out


def _package_text() -> str:
    """The modules of the runtime package as one text, in their order of import and without the imports between them.

    Top-level names are unique in the package (tested), so joining the modules changes no meaning.
    """
    init = ast.parse((PACKAGE / "__init__.py").read_text(encoding="utf-8"))
    (order,) = [
        ast.literal_eval(n.value)
        for n in init.body
        if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "MODULES"
    ]
    imports: set[str] = set()
    bodies: list[str] = []
    for name in order:
        text = (PACKAGE / f"{name}.py").read_text(encoding="utf-8")
        lines = text.splitlines()
        for node in ast.parse(text).body:
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                if isinstance(node, ast.Import):
                    imports.update(f"import {a.name}" for a in node.names)
                for n in range(node.lineno - 1, node.end_lineno or node.lineno):
                    lines[n] = ""
        bodies.append("\n".join(lines))
    return "\n".join([*sorted(imports), *bodies])


def _table(tree: ast.Module, variable: str) -> dict[str, str]:
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == variable for t in node.targets
        ):
            assert isinstance(node.value, ast.Dict)
            return {
                k.value: v.id
                for k, v in zip(node.value.keys, node.value.values, strict=True)
                if isinstance(k, ast.Constant) and isinstance(v, ast.Name)
            }
    raise CADError(
        ErrorCode.INTERNAL_ERROR,
        "The runtime has no handler table.",
        details={"table": variable},
    )


def runtime_extract(operations: list[str]) -> tuple[str, str]:
    """Verbatim source of the runtime code the ``operations`` need, and the digest of all runtime files."""
    text = _package_text()
    tree = ast.parse(text)
    handlers, model_handlers = _table(tree, "HANDLERS"), _table(tree, "MODEL_HANDLERS")
    roots = {
        "validate_object",
        "_Failure",
        "DEFAULT_LINEAR_TOL_MM",
        "DEFAULT_VOLUME_REL_TOL",
    }
    for op in operations:
        function = handlers.get(op) or model_handlers.get(op)
        if function is None:
            raise CADError(
                ErrorCode.EXPORT_UNSUPPORTED,
                "This operation has no macro form.",
                details={"operation": op},
            )
        roots.add(function)
    items = _top_level(tree, text)
    by_name = {name: node for name, node, _ in items if name != "<import>"}
    needed, queue = set(), sorted(roots)
    while queue:
        name = queue.pop()
        if name in needed or name not in by_name:
            continue
        needed.add(name)
        queue.extend(n.id for n in ast.walk(by_name[name]) if isinstance(n, ast.Name))
    parts = [seg for name, _, seg in items if name == "<import>" or name in needed]
    tables = [
        "HANDLERS = {"
        + ", ".join(f'"{k}": {v}' for k, v in handlers.items() if v in needed)
        + "}",
        "MODEL_HANDLERS = {"
        + ", ".join(f'"{k}": {v}' for k, v in model_handlers.items() if v in needed)
        + "}",
    ]
    return "\n\n\n".join([*parts, *tables]), runtime_digest()


def render_macro(
    defn: WorkflowDefinition, supplied: Mapping[str, Any], *, document_name: str
) -> str:
    """Deterministic macro text for ``defn`` with ``supplied`` values. Raises ``CADError``; runs nothing."""
    if (
        not document_name.replace("_", "").replace("-", "").isalnum()
        or len(document_name) > 80
    ):
        raise CADError(
            ErrorCode.INVALID_PARAMETERS,
            "The document name is not allowed.",
            details={"parameter": "document_name"},
        )
    values, sources = resolve_values(defn, supplied)
    steps = []
    for i, step in enumerate(defn.steps):
        steps.append(
            {
                "operation": step.operation,
                "params": validate_params(
                    step.operation, resolve(step.params, values, f"/steps/{i}/params")
                ),
            }
        )
    code, runtime_hash = runtime_extract([s["operation"] for s in steps])
    header = "\n".join(
        [
            '"""Generated by Agentic CAD Studio. Do not edit; generate it again instead.',
            f"Workflow: {defn.name}",
            f"Workflow content hash: {content_hash(defn)}",
            f"Runtime code copied from cad_runtime (sha256 {runtime_hash})",
            "Values (mm): "
            + ", ".join(f"{k}={values[k]:g} ({sources[k]})" for k in sorted(values)),
            "",
            "This macro rebuilds the geometry with the same code the app uses. It does not include the app's approval,",
            "independent re-inspection of the saved file, revision history or rule-pack checks. Run it only if you trust it;",
            "the app never runs a macro. It refuses to overwrite an existing file.",
            '"""',
        ]
    )
    driver = _DRIVER % {
        "output": f"{document_name}.FCStd",
        "steps": repr(json.dumps(steps, sort_keys=True, separators=(",", ":"))),
    }
    return f"{header}\n\n{code}\n{driver}"
