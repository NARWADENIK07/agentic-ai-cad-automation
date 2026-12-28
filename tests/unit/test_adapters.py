"""Adapter layer unit tests (F07): registry, capability detection, routing, isolation."""

import ast
import subprocess
import sys
from pathlib import Path

import pytest

from cad_adapters.base import (
    AdapterConfig,
    AdapterRegistry,
    CADAdapter,
    OperationRequest,
    RoutingRequest,
    select_adapter,
)
from cad_adapters.freecad import FreeCADAdapter, build_capabilities
from cad_adapters.mock import MockAdapter
from common.errors import CADError, ErrorCode
from common.results import ResultEnvelope

ROOT = Path(__file__).resolve().parents[2]
FULL = {
    "part": True,
    "sketcher": True,
    "partdesign": True,
    "techdraw": False,
    "assembly": False,
}


def probe_returning(data):
    return lambda: ResultEnvelope.ok_result(data)


def connected_freecad(modules, version="9.9.9") -> FreeCADAdapter:
    adapter = FreeCADAdapter(
        probe=probe_returning({"freecad_version": version, "modules": modules})
    )
    # an executor is needed by connect only when none is injected; fake the minimum
    adapter._executor = object()  # type: ignore[assignment]
    assert adapter.connect(AdapterConfig(workspace_root="unused")).ok
    return adapter


def mock(adapter_id="mock", operations=None, simulated=False, **kw) -> MockAdapter:
    m = MockAdapter(
        adapter_id=adapter_id, operations=operations, simulated=simulated, **kw
    )
    assert m.connect(AdapterConfig(workspace_root="memory")).ok
    return m


# ------------------------------------------------------------- registry
def test_registry_register_discover_get():
    reg = AdapterRegistry()
    reg.register("b", lambda: mock("b"))
    reg.register_instance(mock("a"))
    assert reg.discover() == ["a", "b"]
    assert reg.get("a") is reg.get("a")  # cached instance
    assert isinstance(reg.get("b"), CADAdapter)


def test_registry_unknown_id_and_duplicate():
    reg = AdapterRegistry()
    reg.register_instance(mock("a"))
    with pytest.raises(CADError) as exc:
        reg.get("nope")
    assert exc.value.code == ErrorCode.ADAPTER_NOT_FOUND and exc.value.details[
        "available"
    ] == ["a"]
    with pytest.raises(CADError) as dup:
        reg.register_instance(mock("a"))
    assert dup.value.code == ErrorCode.CONFLICT
    reg.register_instance(mock("a"), replace=True)


# --------------------------------------------------------- capabilities
def test_capabilities_come_from_the_probe_not_from_constants():
    full = connected_freecad(FULL, "1.2.3").get_capabilities().data
    assert full.cad_version == "1.2.3"
    assert (
        full.operations["add_pad"] == "native"
        and full.operations["create_box"] == "native"
    )
    assert full.features == {
        "sketch_constraints": True,
        "assembly": False,
        "assembly_joints": [],
        "drawing": False,
        "preview_mesh": True,
        "feature_recognition": True,
        "batched_runtime": True,
        # D-048 (C8): this probe has no TechDraw, so no drawing feature is advertised.
        "drawing_hidden_lines": False,
        "drawing_sections": False,
        "drawing_details": False,
        "drawing_dxf": False,
    }

    no_body = connected_freecad({**FULL, "partdesign": False}).get_capabilities().data
    assert no_body.operations["create_box"] == "native"
    for op in (
        "create_sketch",
        "add_pad",
        "add_hole",
        "create_fillet",
        "inspect_document",
    ):
        assert no_body.operations[op] == "unsupported" and no_body.reasons[op]

    nothing = build_capabilities({"freecad_version": "x", "modules": {}})
    assert not nothing.supports("create_box")
    assert nothing.features["drawing"] is False


def test_workbench_detected_as_available_changes_features():
    caps = (
        connected_freecad({**FULL, "techdraw": True, "assembly": True})
        .get_capabilities()
        .data
    )
    assert caps.features["drawing"] is True and caps.features["assembly"] is True


def test_limited_and_translated_levels_are_stated_honestly():
    caps = build_capabilities({"freecad_version": "x", "modules": FULL})
    assert caps.operations["export_document"] == "limited" and caps.formats[
        "export"
    ] == ["FCStd", "STEP", "IGES", "STL"]
    assert caps.formats["import"] == ["FCStd", "STEP", "IGES"]
    assert caps.operations["validate_document"] == "translated"
    assert caps.operations["save_document"] == "unsupported"
    assert all(caps.reasons[o] for o, v in caps.operations.items() if v != "native")


def test_failed_probe_fails_connect_and_stays_disconnected():
    bad = ResultEnvelope.fail(ErrorCode.CAD_NOT_INSTALLED, "FreeCAD was not found.")
    adapter = FreeCADAdapter(probe=lambda: bad)
    adapter._executor = object()  # type: ignore[assignment]
    result = adapter.connect(AdapterConfig(workspace_root="unused"))
    assert not result.ok and result.error.code == ErrorCode.CAD_NOT_INSTALLED
    assert adapter.get_capabilities().error.code == ErrorCode.SESSION_UNAVAILABLE


def test_unsupported_operation_is_refused_before_launching_anything():
    adapter = connected_freecad({**FULL, "sketcher": False})
    result = adapter.execute_operation(OperationRequest(operation="add_pad", params={}))
    assert not result.ok and result.error.code == ErrorCode.CAPABILITY_UNSUPPORTED


def test_export_of_unlisted_format_is_unsupported():
    from cad_adapters.base import DocumentRef, ExportRequest

    adapter = connected_freecad(FULL)
    result = adapter.export_document(
        ExportRequest(document=DocumentRef(name="a"), target_format="OBJ")
    )
    assert not result.ok and result.error.code == ErrorCode.EXPORT_UNSUPPORTED


def test_step_is_listed_only_when_the_part_module_exists():
    with_part = build_capabilities({"freecad_version": "x", "modules": FULL})
    without = build_capabilities(
        {"freecad_version": "x", "modules": {**FULL, "part": False}}
    )
    assert (
        "STEP" in with_part.formats["export"]
        and "STEP" not in without.formats["export"]
    )
    assert without.formats["export"] == ["FCStd"] and without.formats["import"] == [
        "FCStd"
    ]
    assert without.features["feature_recognition"] is False


def test_interchange_formats_need_the_part_module_and_unknown_import_is_refused(
    tmp_path,
):
    from cad_adapters.base import DocumentRef, ExportRequest, GeometryImporter

    adapter = connected_freecad({**FULL, "part": False})
    exported = adapter.export_document(
        ExportRequest(document=DocumentRef(name="a"), target_format="IGES")
    )
    assert not exported.ok and exported.error.code == ErrorCode.EXPORT_UNSUPPORTED
    assert isinstance(adapter, GeometryImporter)
    result = adapter.import_geometry("d", tmp_path / "x.step", "STEP")
    assert not result.ok and result.error.code == ErrorCode.IMPORT_FAILED
    assert result.error.details["reason"] == "unsupported_format"


def test_mock_import_geometry_is_history_free_and_checks_the_header(tmp_path):
    from cad_adapters.base import AdapterConfig, DocumentRef
    from cad_adapters.mock.adapter import MockAdapter

    mock = MockAdapter(import_formats=["STEP"])
    mock.connect(AdapterConfig(workspace_root=str(tmp_path)))
    good = tmp_path / "g.step"
    good.write_bytes(b"ISO-10303-21;\nHEADER;")
    bad = tmp_path / "b.step"
    bad.write_bytes(b"junk")
    assert (
        mock.import_geometry("one", bad, "STEP").error.code == ErrorCode.IMPORT_FAILED
    )
    assert "one" not in mock.documents
    ok = mock.import_geometry("one", good, "STEP")
    assert ok.ok and ok.data["feature_history"] == "none"
    inspected = mock.inspect_document(DocumentRef(name="one")).data
    assert (
        inspected["provenance"]["feature_history"] == "none"
        and inspected["features"] == []
    )
    assert mock.import_geometry("one", good, "STEP").error.code == ErrorCode.CONFLICT
    assert (
        mock.import_geometry("two", good, "IGES").error.details["reason"]
        == "unsupported_format"
    )


# ------------------------------------------------------------- routing
def registry_of(*adapters) -> AdapterRegistry:
    reg = AdapterRegistry()
    for a in adapters:
        reg.register_instance(a)
    return reg


def ops(*unsupported):
    names = ["create_box", "create_sketch", "add_pad", "add_hole"]
    return {n: ("unsupported" if n in unsupported else "native") for n in names}


def test_select_requested_adapter_that_supports_everything():
    reg = registry_of(mock("cad_a", ops()))
    d = select_adapter(
        RoutingRequest(requested_cad="cad_a", required_operations=["add_pad"]), reg
    )
    assert d.decision == "selected" and d.adapter_id == "cad_a"


def test_select_rejects_missing_operation_and_never_substitutes():
    reg = registry_of(mock("cad_a", ops("add_hole")))
    d = select_adapter(
        RoutingRequest(
            requested_cad="cad_a", required_operations=["add_pad", "add_hole"]
        ),
        reg,
    )
    assert d.decision == "rejected" and d.adapter_id == "cad_a"
    assert d.error_code == ErrorCode.CAPABILITY_UNSUPPORTED
    assert d.missing_operations == ["add_hole"] and d.alternatives == []


def test_select_proposes_documented_alternative_but_asks():
    reg = registry_of(mock("cad_a", ops("add_hole")), mock("cad_b", ops()))
    d = select_adapter(
        RoutingRequest(requested_cad="cad_a", required_operations=["add_hole"]), reg
    )
    assert d.decision == "ask" and d.adapter_id == "cad_a"  # never switched silently
    assert [a.adapter_id for a in d.alternatives] == ["cad_b"]
    assert "confirm" in d.message


def test_select_without_request_picks_only_candidate_or_asks():
    one = registry_of(mock("cad_a", ops("add_hole")), mock("cad_b", ops()))
    d = select_adapter(RoutingRequest(required_operations=["add_hole"]), one)
    assert d.decision == "selected" and d.adapter_id == "cad_b"
    both = registry_of(mock("cad_a", ops()), mock("cad_b", ops()))
    assert (
        select_adapter(RoutingRequest(required_operations=["add_hole"]), both).decision
        == "ask"
    )
    none = registry_of(mock("cad_a", ops("add_hole")))
    r = select_adapter(RoutingRequest(required_operations=["add_hole"]), none)
    assert r.decision == "rejected" and r.missing_operations == ["add_hole"]


def test_select_unknown_cad_and_empty_registry():
    reg = registry_of(mock("cad_a", ops()))
    d = select_adapter(
        RoutingRequest(requested_cad="solidworks", required_operations=["add_pad"]), reg
    )
    assert d.decision == "rejected" and d.error_code == ErrorCode.ADAPTER_NOT_FOUND
    assert [a.adapter_id for a in d.alternatives] == ["cad_a"]  # offered, not chosen
    empty = select_adapter(
        RoutingRequest(required_operations=["add_pad"]), AdapterRegistry()
    )
    assert (
        empty.decision == "rejected" and empty.error_code == ErrorCode.ADAPTER_NOT_FOUND
    )


def test_select_reports_limited_operations_and_unconnected_adapter():
    levels = {**ops(), "add_pad": "limited"}
    reg = registry_of(mock("cad_a", levels))
    d = select_adapter(
        RoutingRequest(requested_cad="cad_a", required_operations=["add_pad"]), reg
    )
    assert d.decision == "selected" and d.limited_operations == ["add_pad"]

    cold = MockAdapter(
        adapter_id="cold", simulated=False
    )  # never connected: capabilities fail
    d2 = select_adapter(
        RoutingRequest(requested_cad="cold", required_operations=["add_pad"]),
        registry_of(cold),
    )
    assert d2.decision == "rejected" and d2.error_code == ErrorCode.SESSION_UNAVAILABLE


def test_mock_is_not_proposed_as_an_alternative():
    real = mock("cad_a", ops("add_hole"))
    reg = registry_of(real, mock("mock", ops(), simulated=True))
    d = select_adapter(
        RoutingRequest(requested_cad="cad_a", required_operations=["add_hole"]), reg
    )
    assert d.decision == "rejected" and d.alternatives == []


# ------------------------------------------------------- mock injection
def test_mock_injection_records_and_replays():
    m = mock()
    m.inject_failure("create_box", ErrorCode.EXECUTION_FAILED, times=1)
    box = {
        "length": {"value": 1, "unit": "mm"},
        "width": {"value": 1, "unit": "mm"},
        "height": {"value": 1, "unit": "mm"},
    }
    req = OperationRequest(operation="create_box", params=box, target_name="d1")
    assert m.execute_operation(req).error.code == ErrorCode.EXECUTION_FAILED
    assert m.execute_operation(req).ok  # injection used up
    assert [r.operation for r in m.recorded] == ["create_box", "create_box"]
    m.inject_timeout("create_box")
    t = m.execute_operation(req.model_copy(update={"target_name": "d2"}))
    assert t.error.code == ErrorCode.EXECUTION_TIMEOUT and t.error.retryable
    m.clear_injections()
    assert m.execute_operation(req.model_copy(update={"target_name": "d3"})).ok


# ------------------------------------------------------------ isolation
def _imports(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module)
    return found


VENDOR = {
    "FreeCAD",
    "FreeCADGui",
    "Part",
    "Sketcher",
    "PartDesign",
    "TechDraw",
    "Assembly",
}
# Pure-pydantic schema modules are the only cad_engine code agent-side packages may use.
ALLOWED_ENGINE = ("cad_engine.schemas", "cad_engine.validators.operation_validator")


@pytest.mark.parametrize(
    "package", ["agent_core", "llm_gateway", "cad_ir", "cad_adapters/base", "common"]
)
def test_agent_side_packages_do_not_import_cad_internals_or_freecad(package):
    folder = ROOT / package
    if not folder.exists():
        pytest.skip(f"{package} does not exist yet; the check applies once it does")
    for file in folder.rglob("*.py"):
        for module in _imports(file):
            top = module.split(".")[0]
            assert top not in VENDOR, f"{file} imports {module}"
            if top in ("cad_engine", "backend"):
                assert module.startswith(ALLOWED_ENGINE), f"{file} imports {module}"
            if package != "cad_adapters/base":
                assert not module.startswith(
                    ("cad_adapters.freecad", "cad_adapters.mock")
                ), f"{file} imports adapter {module}"


def test_importing_the_freecad_adapter_does_not_load_freecad():
    code = (
        f"import sys; sys.path.insert(0, {str(ROOT)!r});"
        "import cad_adapters.freecad, cad_adapters.mock;"
        "bad = {'FreeCAD','Part','Sketcher','PartDesign'} & set(sys.modules);"
        "print(sorted(bad)); sys.exit(1 if bad else 0)"
    )
    done = subprocess.run(
        [sys.executable, "-I", "-c", code], cwd=ROOT, capture_output=True, text=True
    )
    assert done.returncode == 0, done.stdout + done.stderr


# ------------------------------------------------------ capability matrix
def test_matrix_renders_reports_and_failures():
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "gen_matrix", ROOT / "scripts" / "gen_capability_matrix.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    report = build_capabilities(
        {"freecad_version": "7.7.7", "modules": {**FULL, "partdesign": False}}
    )
    text = module.render([report], {"onshape": "not configured"})
    assert "freecad 0.1.0 (7.7.7)" in text
    assert "| `add_pad` | — |" in text and "| `create_box` | native |" in text
    assert "Not detected: not configured" in text
