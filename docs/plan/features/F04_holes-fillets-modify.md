# F04 — Holes, fillets, chamfers and parameter modification

| | |
|---|---|
| Phase | 1 CAD core |
| Depends on | F03 |
| Spec depth | detailed |
| Branch | `feature/F04-holes-fillets-modify` |

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F04`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

## 1. Goal

Complete the feature set needed for the flagship part and for editing existing models, without relying on CAD-internal names.

## 2. Read first

- `docs/plan/CONTRACTS.md` C5, C14, C15
- `docs/plan/CODEMAP.md` (F03 modules)
- Do not open other feature files; F03 facts you need are in CODEMAP.md

## 3. Build

- `add_hole`: circular through or blind holes at explicit coordinates on a named face or plane. Coordinates are required inputs. Calls without them are rejected with `MISSING_REQUIRED_PARAMETER`.
- A rectangular/linear hole-pattern helper that expands to explicit hole positions. The pattern is sugar; stored positions are explicit.
- `create_fillet` and `create_chamfer`: select edges with a geometric `EdgeSelector` model (for example edges parallel to Z, edges of the face with normal +Z, edges at a bounding-box corner), never by FreeCAD names like `Edge7` (they change when the model changes). The selector resolves deterministically and reports the matched count. Zero or an unexpected count is an error.
- `modify_parameter`: change a named parameter (sketch dimensional constraint, pad length, hole diameter) on a staged document, recompute, and report which features changed.
- Validator additions: hole count, diameter and center positions measured from geometry compared with expectations.

## 4. Out of scope (do not build)

- Impact analysis across assemblies or drawings (F21)
- Revision promotion (F05)
- Patterns beyond rectangular/linear

## 5. Contracts touched

Uses C5, C14, C15. Documents `EdgeSelector` in C5 (log the addition).

## 6. Tests required

- freecad: plate 120×80×10 with four Ø8 holes at (10,10), (110,10), (10,70), (110,70), measured from the lower-left corner → hole count 4, diameters, positions, volume = 96000 − 4·π·4²·10 mm³ within tolerance
- freecad: fillet on the four vertical edges changes volume as expected
- freecad: an edge selector matching zero edges returns an error
- freecad: `modify_parameter` 8→10 mm hole diameter updates geometry and lists affected features
- unit: `add_hole` without coordinates is rejected

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [x] The flagship plate geometry is reproducible from registered operations alone
- [x] No FreeCAD edge or face names appear in any public operation schema
- [x] Selector semantics documented
- [x] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- EdgeSelector kinds supported and their exact semantics
- Coordinate convention used for hole positions
- How modify_parameter addresses parameters

- **EdgeSelector kinds** (CONTRACTS C5, `cad_engine/schemas/features.py`): `parallel_to_axis {axis}` all straight edges parallel to X/Y/Z, cylinder seams excluded; `face_normal {normal: ±X/±Y/±Z}` all edges of the planar faces with that outward normal at the extreme position (hole rims included); `bbox_corner {x,y,z: min|max}` all edges with a vertex at that bounding-box corner. Optional `expected_count`; zero or mismatch -> `INVALID_OPERATION`, `details.matched`.
- **Hole coordinates**: 2D, in the placement plane's frame from its origin. `face: top|bottom` = XY plane at the part's max/min Z, x/y = global X/Y (plate at origin: measured from the lower-left corner). `plane` + `plane_offset` for others (sketch axes). Cuts opposite the normal; bottom face cuts upward. `positions` required (missing -> `MISSING_REQUIRED_PARAMETER`); `pattern` is expanded to positions in the schema.
- **modify_parameter addressing**: `feature_id` + `parameter`. Sketch: constraint name. Pad/pocket: `length` or a profile-sketch constraint name. Hole (use the pocket id): `diameter`, `x<i>`, `y<i>`. Fillet `radius`, chamfer `size`. Result: `edited_feature`, `affected_features`, `changed_features`, `old_value_mm`, `new_value_mm`.
- A hole is sketch `<id>_sketch` + pocket `<id>`; flagship plate feature order: `base_sketch, base_pad, mount_holes_sketch, mount_holes, corner_fillet`.
- Gotchas: hole sketch is on a fixed plane offset and does not follow a later pad-length change (warning `SKETCH_PLANE_NOT_FOLLOWING`); a fillet radius too large fails with `GEOMETRY_VALIDATION_FAILED` or `EXECUTION_FAILED`; the runtime file is large (see PROGRESS open issues); modeling ops still write a new `.FCStd` per step (F05).
