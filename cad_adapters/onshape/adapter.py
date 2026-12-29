"""Onshape adapter (F28): the C7 contract over Onshape's REST API.

Never imports a vendor SDK; talks HTTP through ``OnshapeClient``. Each adapter document is one
Onshape document with one Part Studio. A local index (``<workspace>/onshape_index.json``) maps
the adapter's document name to the Onshape ids and the ordered steps that built it. The index
holds no credentials. A source document is never modified: an operation on a source creates a
new Onshape document and replays the source's steps, then the new one (Onshape's public docs
show no copy endpoint). Replaying costs API calls, which count against the annual quota.
"""

from __future__ import annotations

import json
import os
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from cad_adapters.base.models import (
    AdapterConfig,
    CapabilityReport,
    DocumentRef,
    ExportRequest,
    OperationRequest,
    Support,
)
from cad_adapters.onshape import mapping
from cad_adapters.onshape.client import (
    ENV_ACCESS,
    ENV_SECRET,
    Credentials,
    OnshapeClient,
    credentials_from_environment,
)
from cad_engine.executor.primitives import (
    MODELING_OPERATIONS,
    PRIMITIVE_OPERATIONS,
    validate_params,
)
from cad_engine.schemas.assembly import ASSEMBLY_OPERATIONS
from cad_engine.schemas.drawing import DRAWING_OPERATIONS
from common.errors import CADError, ErrorCode
from common.ids import IdPrefix, new_id
from common.logging import get_logger
from common.results import Diagnostics, ResultEnvelope

ADAPTER_ID = "onshape"
ADAPTER_VERSION = "0.1.0"
CAD_VERSION = "Onshape cloud (REST API v9 features, v10 documents, v11 export)"
ALL_OPERATIONS = (
    PRIMITIVE_OPERATIONS
    + tuple(MODELING_OPERATIONS)
    + ASSEMBLY_OPERATIONS
    + DRAWING_OPERATIONS
)
EXPORT_POLL_SECONDS = 1.0
EXPORT_POLL_LIMIT = 30
VOLUME_M3_TO_MM3 = (
    1e9  # mass properties are assumed to be SI (m^3); unverified without a live run
)

logger = get_logger(__name__)

_UNVERIFIED = "Feature JSON follows the public docs' pattern but was not verified on a live Onshape account."
_OPERATIONS: dict[str, tuple[Support, str]] = {
    "create_box": (
        "limited",
        f"Built as a rectangle sketch plus extrude. {_UNVERIFIED} The docs show only a circle sketch.",
    ),
    "create_cylinder": (
        "translated",
        "Built as a circle sketch plus extrude (both shapes appear in the public docs).",
    ),
    "create_sphere": (
        "unsupported",
        "A revolve feature is not documented in the public Onshape API pages.",
    ),
    "create_cone": (
        "unsupported",
        "A revolve feature is not documented in the public Onshape API pages.",
    ),
    "add_revolve": (
        "unsupported",
        "A revolve feature is not documented in the public Onshape API pages.",
    ),
    "add_groove": (
        "unsupported",
        "A revolve feature is not documented in the public Onshape API pages.",
    ),
    **{
        name: (
            "unsupported",
            "not implemented for Onshape in this studio",
        )
        for name in (
            "add_linear_pattern",
            "add_polar_pattern",
            "add_mirror",
            "add_shell",
        )
    },
    "add_boss": (
        "unsupported",
        "A sketch on a chosen face, which a boss needs, is not supported on Onshape.",
    ),
    "create_datum_plane": (
        "unsupported",
        "No plane feature request is documented in the public Onshape API pages.",
    ),
    "create_sketch": (
        "limited",
        f"Rectangles and circles on the origin planes only, no constraints or offsets. {_UNVERIFIED}",
    ),
    "add_pad": (
        "native",
        "Blind, one-sided extrude (new body). Reversed, mid-plane and through-all are refused.",
    ),
    "add_pocket": (
        "limited",
        f"Extrude with operation REMOVE. {_UNVERIFIED} Same option limits as add_pad.",
    ),
    "add_hole": (
        "unsupported",
        "No hole feature request is documented in the public Onshape API pages.",
    ),
    "create_fillet": (
        "unsupported",
        "No fillet request is documented in the public Onshape API pages.",
    ),
    "create_chamfer": (
        "unsupported",
        "No chamfer request is documented in the public Onshape API pages.",
    ),
    "modify_parameter": (
        "unsupported",
        "Editing an existing feature is not implemented for Onshape.",
    ),
    "inspect_document": (
        "limited",
        "Feature status and volume are read; no bounding box endpoint is documented, so it is reported as unmeasured.",
    ),
    "validate_document": (
        "limited",
        "Checks feature status and volume; geometry checks that need a bounding box are unmeasured.",
    ),
    "export_document": (
        "limited",
        "STEP only, through the asynchronous translation endpoint.",
    ),
    "save_document": (
        "unsupported",
        "Onshape saves continuously; there is no save operation.",
    ),
}


def build_capabilities() -> CapabilityReport:
    operations: dict[str, Support] = {}
    reasons: dict[str, str] = {}
    for name in ALL_OPERATIONS:
        level, reason = _OPERATIONS.get(
            name,
            (
                "unsupported",
                "Assemblies and drawings are out of scope for the Onshape adapter.",
            ),
        )
        operations[name] = level
        if level != "native":
            reasons[name] = reason
    for name in ("validate_document", "export_document", "save_document"):
        operations[name] = _OPERATIONS[name][0]
        if operations[name] != "native":
            reasons[name] = _OPERATIONS[name][1]
    return CapabilityReport(
        adapter_id=ADAPTER_ID,
        adapter_version=ADAPTER_VERSION,
        cad_version=CAD_VERSION,
        operations=operations,
        features={
            "cloud": True,
            "sketch_constraints": False,
            "batched_runtime": False,
            "assembly": False,
            "drawing": False,
            "preview_mesh": False,
            "bounding_box": False,
            "feature_recognition": False,
        },
        formats={"export": ["STEP"], "import": []},
        reasons=reasons,
    )


class OnshapeAdapter:
    adapter_id = ADAPTER_ID
    adapter_version = ADAPTER_VERSION

    def __init__(
        self,
        client_factory: Callable[[Credentials, float], OnshapeClient] | None = None,
        credentials: Credentials | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._client_factory = client_factory or (
            lambda creds, timeout: OnshapeClient(creds, timeout_seconds=timeout)
        )
        self._credentials = credentials
        self._sleep = sleep
        self._client: OnshapeClient | None = None
        self._workspace: Path | None = None
        self._lock = threading.Lock()
        self._results: dict[str, ResultEnvelope[dict[str, Any]]] = {}

    # ------------------------------------------------------------ helpers
    @staticmethod
    def _diag(started: float, op_id: str | None = None) -> Diagnostics:
        return Diagnostics(
            operation_id=op_id,
            adapter_id=ADAPTER_ID,
            duration_ms=int((time.perf_counter() - started) * 1000),
        )

    def _not_connected(self, started: float) -> ResultEnvelope[Any]:
        return ResultEnvelope.fail(
            ErrorCode.SESSION_UNAVAILABLE,
            "The adapter is not connected. Call connect first.",
            diagnostics=self._diag(started),
        )

    @property
    def _index_path(self) -> Path:
        assert self._workspace is not None
        return self._workspace / "onshape_index.json"

    def _read_index(self) -> dict[str, Any]:
        try:
            return json.loads(self._index_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}

    def _write_index(self, index: dict[str, Any]) -> None:
        tmp = self._index_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(index, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(tmp, self._index_path)

    # ----------------------------------------------------------- contract
    def connect(self, config: AdapterConfig) -> ResultEnvelope[dict[str, Any]]:
        started = time.perf_counter()
        credentials = self._credentials or credentials_from_environment()
        if credentials is None:
            return ResultEnvelope.fail(
                ErrorCode.SESSION_UNAVAILABLE,
                f"Onshape credentials are missing. Set {ENV_ACCESS} and {ENV_SECRET} in the environment.",
                retryable=False,
                diagnostics=self._diag(started),
            )
        self._workspace = Path(config.workspace_root)
        self._workspace.mkdir(parents=True, exist_ok=True)
        self._client = self._client_factory(credentials, config.timeout_seconds)
        return ResultEnvelope.ok_result(
            {"connected": True, "cad_version": CAD_VERSION, "network_checked": False},
            diagnostics=self._diag(started),
        )

    def disconnect(self) -> ResultEnvelope[dict[str, Any]]:
        started = time.perf_counter()
        if self._client is not None:
            self._client.close()
        self._client = None
        return ResultEnvelope.ok_result(
            {"connected": False}, diagnostics=self._diag(started)
        )

    def health_check(self) -> ResultEnvelope[dict[str, Any]]:
        started = time.perf_counter()
        if self._client is None:
            return self._not_connected(started)
        # No request is sent: the annual quota counts every call.
        return ResultEnvelope.ok_result(
            {"healthy": True, "network_checked": False}, diagnostics=self._diag(started)
        )

    def get_capabilities(self) -> ResultEnvelope[CapabilityReport]:
        started = time.perf_counter()
        if self._client is None:
            return self._not_connected(started)
        return ResultEnvelope.ok_result(
            build_capabilities(), diagnostics=self._diag(started)
        )

    # --------------------------------------------------------- operations
    def execute_operation(
        self, operation: OperationRequest
    ) -> ResultEnvelope[dict[str, Any]]:
        started = time.perf_counter()
        if self._client is None:
            return self._not_connected(started)
        op_id = operation.operation_id or new_id(IdPrefix.OPERATION)
        diagnostics = self._diag(started, op_id)
        with self._lock:
            if operation.operation_id and operation.operation_id in self._results:
                return self._results[operation.operation_id]
            try:
                data = self._execute(operation, op_id)
            except CADError as exc:
                return ResultEnvelope.from_error(
                    exc, diagnostics=self._diag(started, op_id)
                )
            result = ResultEnvelope.ok_result(data, diagnostics=diagnostics)
            if operation.operation_id:
                self._results[operation.operation_id] = result
            return result

    def _execute(self, operation: OperationRequest, op_id: str) -> dict[str, Any]:
        assert self._client is not None
        name = operation.operation
        if name not in ALL_OPERATIONS:
            raise CADError(ErrorCode.UNKNOWN_OPERATION, "Operation is not registered.")
        level, reason = _OPERATIONS.get(
            name, ("unsupported", "Out of scope for the Onshape adapter.")
        )
        if level == "unsupported":
            raise CADError(
                ErrorCode.CAPABILITY_UNSUPPORTED,
                f"The Onshape adapter does not support '{name}'.",
                details={"reason": reason},
            )
        params = validate_params(name, operation.params)
        if (
            name == "inspect_document"
        ):  # read-only: returns the inspection of the source, writes nothing
            if operation.source is None:
                raise CADError(
                    ErrorCode.MISSING_REQUIRED_PARAMETER,
                    "inspect_document needs a source document.",
                )
            record = self._record(operation.source)
            facts = self._read_facts(record)
            return {
                "document": operation.source.name,
                "features": facts["features"],
                "volume_mm3": facts["volume_mm3"],
                "bbox_mm": None,
                "validation": self._validation_from(facts, record["steps"]),
            }
        if name in ("add_pad", "add_pocket"):
            mapping.refuse_unmapped_extrude_options(params)
        steps = (
            mapping.primitive_steps(name, params)
            if name in PRIMITIVE_OPERATIONS
            else [{"operation": name, "params": params}]
        )
        if name == "create_sketch":
            mapping.sketch_feature(
                params["sketch_id"], params
            )  # refuse unsupported geometry before any request
        index = self._read_index()
        source_steps: list[dict[str, Any]] = []
        if operation.source is not None:
            if operation.source.name not in index:
                raise CADError(
                    ErrorCode.DOCUMENT_NOT_FOUND, "The source document does not exist."
                )
            source_steps = list(index[operation.source.name]["steps"])
        elif name in ("add_pad", "add_pocket"):
            raise CADError(
                ErrorCode.MISSING_REQUIRED_PARAMETER,
                "This operation needs a source document.",
            )
        target = operation.target_name or op_id
        if target in index:
            raise CADError(
                ErrorCode.CONFLICT, "Document already exists; it is never overwritten."
            )
        record = self._build_document(target, source_steps + steps)
        record["steps"] = source_steps + steps
        index[target] = record
        self._write_index(index)
        validation = self._validation(record)
        return {"operation": name, "document": target, "validation": validation}

    def _build_document(self, name: str, steps: list[dict[str, Any]]) -> dict[str, Any]:
        client = self._client
        assert client is not None
        created = client.request("POST", "/api/v10/documents", json={"name": name})
        did = created["id"]
        try:
            wid = created["defaultWorkspace"]["id"]
            elements = client.request(
                "GET", f"/api/v10/documents/d/{did}/w/{wid}/elements"
            )
            eid = next(
                e["id"] for e in elements if e.get("elementType") == "PARTSTUDIO"
            )
            features: dict[str, str] = {}
            for step in steps:
                self._apply_step(did, wid, eid, step, features)
        except (CADError, KeyError, StopIteration, TypeError) as exc:
            self._discard(did)  # never leave a half-built document behind
            if isinstance(exc, CADError):
                raise
            raise CADError(
                ErrorCode.EXECUTION_FAILED, "Onshape answered in an unexpected shape."
            ) from exc
        return {"did": did, "wid": wid, "eid": eid}

    def _discard(self, did: str) -> None:
        try:
            assert self._client is not None
            self._client.request(
                "DELETE", f"/api/v10/documents/{did}", params={"forever": "false"}
            )
        except CADError:
            logger.warning("onshape_discard_failed")

    def _apply_step(
        self,
        did: str,
        wid: str,
        eid: str,
        step: dict[str, Any],
        features: dict[str, str],
    ) -> None:
        client = self._client
        assert client is not None
        base = f"/api/v9/partstudios/d/{did}/w/{wid}/e/{eid}/features"
        operation, params = step["operation"], step["params"]
        if operation == "create_sketch":
            body = {"feature": mapping.sketch_feature(params["sketch_id"], params)}
            response = client.request("POST", base, json=body)
            features[params["sketch_id"]] = self._checked_feature_id(
                response, params["sketch_id"]
            )
        elif operation in ("add_pad", "add_pocket"):
            if params["sketch_id"] not in features:
                raise CADError(
                    ErrorCode.INVALID_PARAMETERS,
                    "The sketch of this feature does not exist in the source document.",
                )
            body = mapping.extrude_feature(
                params["feature_id"],
                features[params["sketch_id"]],
                params["length"],
                remove=operation == "add_pocket",
            )
            response = client.request("POST", base, json=body)
            features[params["feature_id"]] = self._checked_feature_id(
                response, params["feature_id"]
            )
        else:  # guarded earlier; never substitute
            raise CADError(
                ErrorCode.CAPABILITY_UNSUPPORTED,
                f"The Onshape adapter does not support '{operation}'.",
            )

    @staticmethod
    def _checked_feature_id(response: dict[str, Any], name: str) -> str:
        status = (response.get("featureState") or {}).get("featureStatus")
        if status != "OK":
            raise CADError(
                ErrorCode.EXECUTION_FAILED,
                f"Onshape could not regenerate feature '{name}'.",
                details={"feature": name, "feature_status": status},
            )
        return response["feature"]["featureId"]

    # ---------------------------------------------------- inspect / validate
    def _record(self, document: DocumentRef) -> dict[str, Any]:
        record = self._read_index().get(document.name)
        if record is None:
            raise CADError(ErrorCode.DOCUMENT_NOT_FOUND, "The document does not exist.")
        return record

    def _read_facts(self, record: dict[str, Any]) -> dict[str, Any]:
        assert self._client is not None
        did, wid, eid = record["did"], record["wid"], record["eid"]
        listing = self._client.request(
            "GET", f"/api/v9/partstudios/d/{did}/w/{wid}/e/{eid}/features"
        )
        states = listing.get("featureStates", {})
        features = [
            {
                "id": f.get("name", f.get("featureId")),
                "type": f.get("featureType"),
                "state": "valid"
                if states.get(f.get("featureId"), {}).get("featureStatus") == "OK"
                else "error",
                "feature_status": states.get(f.get("featureId"), {}).get(
                    "featureStatus"
                ),
            }
            for f in listing.get("features", [])
        ]
        volume_mm3 = None
        if any(f["type"] == "extrude" for f in features):
            mass = self._client.request(
                "GET", f"/api/v9/partstudios/d/{did}/w/{wid}/e/{eid}/massproperties"
            )
            bodies = mass.get("bodies", {})
            body = bodies.get("-all-") or next(iter(bodies.values()), {})
            if body.get("hasMass") and body.get("volume"):
                volume_mm3 = float(body["volume"][0]) * VOLUME_M3_TO_MM3
        return {"features": features, "volume_mm3": volume_mm3}

    @staticmethod
    def _validation_from(
        facts: dict[str, Any], steps: list[dict[str, Any]]
    ) -> dict[str, Any]:
        checks = [
            {
                "id": "onshape_feature_status",
                "type": "feature_status",
                "status": "pass"
                if all(f["state"] == "valid" for f in facts["features"])
                else "fail",
                "message": "Every feature regenerated with status OK."
                if all(f["state"] == "valid" for f in facts["features"])
                else "At least one feature did not regenerate.",
            }
        ]
        if any(s["operation"] == "add_pad" for s in steps):
            volume = facts["volume_mm3"]
            checks.append(
                {
                    "id": "onshape_volume_positive",
                    "type": "volume",
                    "status": "unmeasured"
                    if volume is None
                    else ("pass" if volume > 0 else "fail"),
                    "message": "Onshape reported no mass properties."
                    if volume is None
                    else f"Volume {volume:.3f} mm3.",
                }
            )
        checks.append(
            {
                "id": "onshape_bounding_box",
                "type": "bounding_box",
                "status": "unmeasured",
                "message": "No bounding box endpoint is documented for Onshape; size was not measured.",
            }
        )
        if any(c["status"] == "fail" for c in checks):
            status = "fail"
        elif all(c["status"] == "pass" for c in checks):
            status = "pass"
        else:
            status = "warn"
        return {"status": status, "checks": checks}

    def _validation(self, record: dict[str, Any]) -> dict[str, Any]:
        return self._validation_from(self._read_facts(record), record["steps"])

    def inspect_document(self, document: DocumentRef) -> ResultEnvelope[dict[str, Any]]:
        started = time.perf_counter()
        if self._client is None:
            return self._not_connected(started)
        try:
            record = self._record(document)
            facts = self._read_facts(record)
        except CADError as exc:
            return ResultEnvelope.from_error(exc, diagnostics=self._diag(started))
        data = {
            "document": document.name,
            "features": facts["features"],
            "volume_mm3": facts["volume_mm3"],
            "bbox_mm": None,
            "validation": self._validation_from(facts, record["steps"]),
        }
        return ResultEnvelope.ok_result(data, diagnostics=self._diag(started))

    def validate_document(
        self, document: DocumentRef
    ) -> ResultEnvelope[dict[str, Any]]:
        inspected = self.inspect_document(document)
        if not inspected.ok or inspected.data is None:
            return inspected
        return ResultEnvelope.ok_result(
            {"document": document.name, "validation": inspected.data["validation"]},
            diagnostics=inspected.diagnostics,
        )

    # -------------------------------------------------------------- export
    def export_document(self, request: ExportRequest) -> ResultEnvelope[dict[str, Any]]:
        started = time.perf_counter()
        if self._client is None:
            return self._not_connected(started)
        if request.target_format.upper() != "STEP":
            return ResultEnvelope.fail(
                ErrorCode.EXPORT_UNSUPPORTED,
                f"Export to {request.target_format} is not supported by this adapter.",
                details={"supported": ["STEP"]},
                diagnostics=self._diag(started),
            )
        try:
            record = self._record(request.document)
            data = self._export_step(request.document.name, record)
        except CADError as exc:
            return ResultEnvelope.from_error(exc, diagnostics=self._diag(started))
        return ResultEnvelope.ok_result(data, diagnostics=self._diag(started))

    def _export_step(self, name: str, record: dict[str, Any]) -> dict[str, Any]:
        client = self._client
        assert client is not None and self._workspace is not None
        did, wid, eid = record["did"], record["wid"], record["eid"]
        started = client.request(
            "POST",
            f"/api/v11/partstudios/d/{did}/w/{wid}/e/{eid}/export/step",
            json={"storeInDocument": True},
        )
        translation_id = started["id"]
        for _ in range(EXPORT_POLL_LIMIT):
            state = client.request("GET", f"/api/v9/translations/{translation_id}")
            if state.get("requestState") == "DONE":
                break
            if state.get("requestState") == "FAILED":
                raise CADError(
                    ErrorCode.EXPORT_FAILED,
                    "Onshape could not translate the Part Studio to STEP.",
                )
            self._sleep(EXPORT_POLL_SECONDS)
        else:
            raise CADError(
                ErrorCode.EXECUTION_TIMEOUT,
                "The Onshape STEP translation did not finish in time.",
                retryable=True,
            )
        try:
            element = state["resultElementIds"][0]
            content = client.request(
                "GET",
                f"/api/v6/blobelements/d/{did}/w/{wid}/e/{element}",
                accept="application/octet-stream",
                raw=True,
            )
        except (KeyError, IndexError, TypeError) as exc:
            raise CADError(
                ErrorCode.EXPORT_FAILED,
                "Onshape finished the translation but gave no file.",
            ) from exc
        if not content.lstrip().startswith(b"ISO-10303-21"):
            raise CADError(
                ErrorCode.EXPORT_FAILED, "The exported file is not a STEP file."
            )
        target = self._workspace / "exports" / f"{name}.step"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        return {"format": "STEP", "file": target.as_posix(), "size_bytes": len(content)}
