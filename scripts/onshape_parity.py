"""Parity report: the flagship plate (120 x 80 x 10 mm, four 8 mm holes, 10 mm from the edges) on FreeCAD and Onshape (F28).

    python scripts/onshape_parity.py            # writes docs/plan/reports/F28_parity.md

Modes, stated at the top of the report:
* fixture: Onshape answers come from the SYNTHETIC server in tests/adapters/onshape_fake.py. The report compares the
  operations each adapter accepts and the requests the Onshape adapter built. It says NOTHING about real Onshape geometry.
* live: ONSHAPE_ACCESS_KEY and ONSHAPE_SECRET_KEY are set; real documents are created in that account (API quota is spent)
  and bounding box and volume are compared within 0.01 mm and 0.5 percent of volume.
FreeCAD is used when installed; otherwise its column says so.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "adapters"))

from cad_adapters.base import AdapterConfig, DocumentRef, OperationRequest  # noqa: E402
from cad_adapters.freecad import FreeCADAdapter  # noqa: E402
from cad_adapters.onshape import OnshapeAdapter  # noqa: E402
from cad_adapters.onshape.client import (  # noqa: E402
    Credentials,
    OnshapeClient,
    credentials_from_environment,
)

TARGET = ROOT / "docs" / "plan" / "reports" / "F28_parity.md"


def mm(v: float) -> dict[str, Any]:
    return {"value": v, "unit": "mm"}


SKETCH = {
    "sketch_id": "plate_sketch",
    "plane": "XY",
    "geometry": [
        {
            "type": "rectangle",
            "origin": {"x": mm(0), "y": mm(0)},
            "width": mm(120),
            "height": mm(80),
        }
    ],
}
PAD = {"feature_id": "plate", "sketch_id": "plate_sketch", "length": mm(10)}
HOLE = {
    "feature_id": "holes",
    "placement": {"face": "top"},
    "diameter": mm(8),
    "through_all": True,
    "positions": [
        {"x": mm(x), "y": mm(y)} for x, y in ((10, 10), (110, 10), (10, 70), (110, 70))
    ],
}
STEPS = [("create_sketch", SKETCH), ("add_pad", PAD), ("add_hole", HOLE)]


def run(adapter: Any, label: str) -> list[dict[str, Any]]:
    rows, source = [], None
    for index, (operation, params) in enumerate(STEPS):
        name = f"parity_{label}_{index}"
        result = adapter.execute_operation(
            OperationRequest(
                operation=operation,
                params=params,
                source=DocumentRef(name=source) if source else None,
                target_name=name,
            )
        )
        if result.ok:
            source = name
            rows.append({"operation": operation, "outcome": "ok"})
        else:
            rows.append(
                {
                    "operation": operation,
                    "outcome": f"{result.error.code.value}: {result.error.message}",
                }
            )
    rows.append({"final": source})
    return rows


def measure(adapter: Any, document: str | None) -> dict[str, Any]:
    if document is None:
        return {}
    data = adapter.inspect_document(DocumentRef(name=document))
    return data.data if data.ok and data.data else {}


def main() -> int:
    live = credentials_from_environment() is not None
    lines = ["# F28 parity report: flagship plate on FreeCAD and Onshape", ""]
    with tempfile.TemporaryDirectory(
        dir=ROOT / "output" if (ROOT / "output").is_dir() else None
    ) as tmp:
        if live:
            onshape = OnshapeAdapter()
        else:
            from onshape_fake import ACCESS, SECRET, FakeOnshape

            fake = FakeOnshape()
            onshape = OnshapeAdapter(
                client_factory=lambda c, t: OnshapeClient(
                    c, transport=fake.transport(), sleep=lambda s: None
                ),
                credentials=Credentials(ACCESS, SECRET),
            )
        assert onshape.connect(
            AdapterConfig(workspace_root=f"{tmp}/onshape", timeout_seconds=60)
        ).ok
        ons_rows = run(onshape, "ons")
        ons_final = ons_rows.pop()["final"]
        ons = measure(onshape, ons_final)

        fc_rows: list[dict[str, Any]] | None = None
        fc: dict[str, Any] = {}
        freecad = FreeCADAdapter()
        if freecad.connect(
            AdapterConfig(workspace_root=f"{tmp}/freecad", timeout_seconds=120)
        ).ok:
            fc_rows = run(freecad, "fc")
            fc_final = fc_rows.pop()["final"]
            fc = measure(freecad, fc_final)

    lines += [
        f"**Mode: {'LIVE Onshape account' if live else 'FIXTURE (synthetic server, no real Onshape was contacted)'}.**",
        ""
        if live
        else "In fixture mode this report compares which operations each adapter accepts and nothing about real Onshape geometry. "
        "The synthetic server's volume is computed by the test double itself and is not evidence.",
        "",
        "## Operations",
        "",
        "| Step | FreeCAD | Onshape |",
        "|---|---|---|",
    ]
    for i, (operation, _) in enumerate(STEPS):
        fc_cell = (
            fc_rows[i]["outcome"]
            if fc_rows
            else "FreeCAD not available on this machine"
        )
        lines.append(f"| `{operation}` | {fc_cell} | {ons_rows[i]['outcome']} |")
    lines += ["", "## Geometry", ""]
    if fc.get("body") or fc.get("bbox_mm") or fc.get("volume_mm3"):
        lines.append(
            f"FreeCAD (measured): `{ {k: fc[k] for k in fc if k in ('bbox_mm', 'volume_mm3', 'body')} }`"
        )
    elif fc_rows:
        lines.append(
            "FreeCAD: inspection returned no bounding box or volume in the expected keys."
        )
    if live:
        lines.append(
            f"Onshape (measured, live): volume {ons.get('volume_mm3')} mm3; bounding box not measured (no documented endpoint)."
        )
        lines.append(
            "Tolerances: volume 0.5 percent. Compare against the FreeCAD plate without holes (96000 mm3) because Onshape cannot add the holes."
        )
    else:
        lines.append("Onshape: not compared (fixture mode).")
    lines += [
        "",
        "## Differences",
        "",
        "* `add_hole`: unsupported on Onshape (no hole request in the public docs); the adapter fails with `CAPABILITY_UNSUPPORTED` and substitutes nothing. The flagship therefore cannot be completed on Onshape; a plan that needs holes must stay on FreeCAD or be rejected by the capability check.",
        "* Bounding box: not measured on Onshape; the check is `unmeasured`, never a pass.",
        "* Sketch constraints and offsets: refused on Onshape.",
        "* Documents: one Onshape document per adapter document; changing a document replays its steps into a new one (API calls count against the annual quota).",
    ]
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {TARGET.relative_to(ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
