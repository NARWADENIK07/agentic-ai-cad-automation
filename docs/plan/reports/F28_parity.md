# F28 parity report: flagship plate on FreeCAD and Onshape

**Mode: FIXTURE (synthetic server, no real Onshape was contacted).**
In fixture mode this report compares which operations each adapter accepts and nothing about real Onshape geometry. The synthetic server's volume is computed by the test double itself and is not evidence.

## Operations

| Step | FreeCAD | Onshape |
|---|---|---|
| `create_sketch` | ok | ok |
| `add_pad` | ok | ok |
| `add_hole` | ok | CAPABILITY_UNSUPPORTED: The Onshape adapter does not support 'add_hole'. |

## Geometry

FreeCAD (measured): `{'body': {'id': 'Body', 'tip': 'holes', 'solid_count': 1, 'volume_mm3': 93989.38070170255, 'bounding_box_mm': {'min': [0.0, 0.0, 0.0], 'max': [120.0, 80.0, 10.0], 'size': [120.0, 80.0, 10.0]}, 'holes': [{'diameter_mm': 8.0, 'center_mm': [10.0, 10.0, -10.0], 'axis': [0.0, 0.0, 1.0], 'depth_mm': 10.0}, {'diameter_mm': 8.0, 'center_mm': [10.0, 70.0, -10.0], 'axis': [0.0, 0.0, 1.0], 'depth_mm': 10.0}, {'diameter_mm': 8.0, 'center_mm': [110.0, 10.0, -10.0], 'axis': [0.0, 0.0, 1.0], 'depth_mm': 10.0}, {'diameter_mm': 8.0, 'center_mm': [110.0, 70.0, -10.0], 'axis': [0.0, 0.0, 1.0], 'depth_mm': 10.0}]}}`
Onshape: not compared (fixture mode).

## Differences

* `add_hole`: unsupported on Onshape (no hole request in the public docs); the adapter fails with `CAPABILITY_UNSUPPORTED` and substitutes nothing. The flagship therefore cannot be completed on Onshape; a plan that needs holes must stay on FreeCAD or be rejected by the capability check.
* Bounding box: not measured on Onshape; the check is `unmeasured`, never a pass.
* Sketch constraints and offsets: refused on Onshape.
* Documents: one Onshape document per adapter document; changing a document replays its steps into a new one (API calls count against the annual quota).
