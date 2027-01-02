# CONTRACTS — shared interfaces

**Version:** 1.59 (1.59: wording only, no interface changes: the release switch `whole_parts` needs the four conditions of D-103, and the ticks at assumptions are a rule of the web app: C9, C24, ADR D-103; 1.58: whole parts from text, off by default: a draft becomes CAD-IR 0.3, the intent `create_part`, its approval, groups of holes and volume in the validation, the release switch of a model: C6, C9, C12, C14, C24, ADR D-103; 1.57: `add_shell`: C5, C6, C13, C14, C15, ADR D-095; 1.56: edges by one face and by a loop: C5, ADR D-094; 1.55: the edges of a fillet or chamfer are chosen again by a stored rule after a change: C5, C14, ADR D-093; 1.54: linear and polar pattern, mirror, boss, holes with a counterbore, countersink or thread: C5, C6, C8, C13, C14, C15, C18, ADR D-092; 1.53: datum planes, revolve, groove, more sketch geometry, faces chosen by a rule that is applied again after a change, CAD-IR 0.3: C5, C6, C8, C13, C14, C15, C18, ADR D-091; 1.52: separate bores on one axis are separate holes; `hole_count` of `add_hole` counts positions: C14, C15, C20, ADR D-089; 1.51: when a CAD process was stopped but could not be ended, the error, the last event of the job and the user say so: C10, C13, ADR D-088 point 9a; 1.50: a chain of steps runs in one FreeCAD process: protocol v2, the optional `BatchExecutor` and the feature `batched_runtime`: C7, C8, C13, ADR D-088; 1.49: the FreeCAD runtime is the package `cad_runtime`, its folder comes in `CADSTUDIO_RUNTIME_PATH`, and the digest of the live add-on covers every runtime file: C13, C23, ADR D-087; 1.48: an answer without the number that was asked for is `not_found`, a plain question called a change is looked up, an order to build something else keeps its refusal also as a sure change or inspection: C2, C9, C20, ADR D-086; 1.47: an answer from documents is looked at a second time by the same local model, repeats are dropped, a refused plain question is looked up, an order to build something else keeps its refusal: C2, C9, C20, ADR D-085; 1.46: questions answered from project documents with citations, by a local model only, and a knowledge upload as a job: C9, C10, C11, C20, ADR D-084; 1.45: a drawing is uploaded as a job, listed and deleted, one role has one value, places as the page is shown: C10, C11, C19, ADR D-083; 1.44: a failed request can say why with a fixed `reason`: C2, C11, ADR D-082; 1.43: a new part gets the name the request says, or the question `document_name`: C9, C11, C12, ADR D-081; 1.42: assistant tokens, `proposed_by` and the MCP tools: C4, C11, C12, C25, ADR D-080; 1.41: the model policy, the budget and the usage of a project: C2, C4, C24, ADR D-079; 1.40: reasons of a cloud model call in `details.reason`: C2, ADR D-078; 1.39: a saved change shows in the FreeCAD window, messages `name_tab` and `show_revision`: C23, C11, ADR D-077; 1.38: an applied change carries the artifacts `native_revision` and `preview_mesh`: C11, ADR D-075; 1.37: a change whose values are already there ends as `unchanged` with `NOTHING_TO_CHANGE`, no approval, no revision: C9, C18, ADR D-074; 1.36: cuts on the top face follow the thickness, warning `HOLE_END_CHANGED`, `moved_sketches`: C14, C18, ADR D-073; 1.35: a change request may hold several changes, impact report version 2, the result is measured against the request: C11, C14, C18, ADR D-072; 1.34 adds the live view messages C23 and the adapter `freecad_live`: C7, C8, C11, C23, ADR D-070; 1.33 adds the warning `FCSTD_PAGE_NOT_READABLE` at every FCStd export of a drawing: C22, ADR D-067; 1.32 adds the warning `FCSTD_SAMPLE_TITLE_BLOCK` at the FCStd export of a drawing saved before: C22, ADR D-066; 1.31 adds the warning `DXF_HIDDEN_EDGES_SOLID` and `report.dxf_solid_hidden_edges`: C8, C22, ADR D-063; 1.30 adds the warning `DXF_OMITS_VIEW_GRAPHICS` and `report.dxf_omitted_view_graphics`: C8, C22, ADR D-062; 1.29 adds `layout_rules` 3 and the check `dxf_text_places`: C13, C14, C15, C22, ADR D-061; 1.28 adds `layout_rules`, hole callouts outside the part and a stricter `dimension_labels_clear`: C13, C14, C15, C22, ADR D-060; 1.27 raises the holes a new drawing dimensions to 32 and stores the limit in each drawing: C5, C13, C15, C22, ADR D-059; 1.26 adds `layout_frames` and `layout_area` to the sheet and `source_document` to documents: C22, ADR D-058; 1.25 adds `projection_stated`, the projection on plain sheets, its check and `DXF_OMITS_PROJECTION`: C13, C14, C15, ADR D-057; 1.24 adds grouped hole callouts and says when an inspection was cut short: C5, C13, C14, C15, C22, ADR D-056; 1.23 changes what a new scale does to views placed by hand, C22, ADR D-054; 1.22 adds `LayoutPatch`, the layout route, drawing exports, rollback of a drawing and the limits of measuring in a request: C10, C11, C12, C22, ADRs D-053, D-054; 1.21 adds the drawing-sheet routes, `drawing.create` and `drawing.edit`, the job kind `drawing_build` and how `document_type` is measured: C10, C11, C22, ADRs D-051, D-052, D-053; 1.20 adds the C4 prefix `drw_`, `document_type` and how a drawing revision is stored, C22, ADR D-051; 1.19 states when a drawing export is refused, C13 and C14, ADR D-048 addendum 11; 1.18 adds the C14 id `dimension_labels_clear`, ADR D-048 addendum 8; 1.17 adds drawing data v3 on C15 and depth dimensions, ADR D-047; adds the F33 drawing operations `inspect_shape`, `add_section_view`, `add_detail_view`, `add_annotation`, `set_title_block`, the `projection` and `show_hidden` parameters, DXF export, C8 rows and features, C13 notes and the C14 ids, ADR D-048; 1.16 adds drawing data v2 on C15 and the new C22 DrawingSpec v1, ADR D-046; 1.15 adds the assembly check id `joint_faces_<joint_id>` to C14, ADR D-044; 1.14 adds workflows and batches: C21 new, C4 prefixes `wf_` `bat_`, C10 and C12 notes, C11 routes, ADR D-038; frozen at 1.0 at the end of F10, ADR D-021; 1.1 adds C11 implementation notes, ADR D-023; 1.2 adds C10 implementation notes, ADR D-024; 1.3 adds C2/C11 authentication notes, ADR D-025; 1.4 adds the preview artifact: C8, C11, C13 notes, ADR D-028; 1.5 adds the project-screen routes and actions: C11 notes, ADR D-029; 1.6 adds C16 bridge protocol, ADR D-030; 1.7 adds C17 desktop channel allowlist, ADR D-031; 1.8 adds C18 impact report and change requests, plus an optional `DocumentImporter` note on C7, ADR D-032; 1.9 adds conversion: `GeometryImporter` on C7, formats on C8, runtime ops on C13, `provenance` and `recognized` on C15, import and export routes on C11, ADR D-033; 1.10 adds assemblies: C5 names, C6 schema 0.2, C8 `assembly_joints`, C12 rule, C13 operations, C14 check ids, C15 assembly model, ADR D-034; 1.11 adds drawings: C5 names, C8 rows, C12 note, C13 operations, C14 check ids, C15 drawing data, ADR D-035; 1.12 adds drawing intake: C19 new, C6 confirmation gate, C9 and C10 pause notes, C11 routes, ADR D-036; 1.13 adds knowledge and rule packs: C20 new, C11 routes, C14 rule checks, C2 usage notes, ADR D-037). Any change needs an ADR in `DECISIONS.md`, a version bump, updated tests and a line in PROGRESS.md.
**Change rule:** edit only with an ADR in `DECISIONS.md`, a version bump here, updated tests, and a line in PROGRESS.md → Contract changes log. Where an older document uses a different name, this file wins. F00 may map existing code names onto these; existing code names win for operations that already exist, and the mapping is recorded under C5.

---

## C1 Result envelope

Every service, adapter and executor call returns this shape.

```json
{
  "ok": true,
  "data": {},
  "error": null,
  "warnings": [{"code": "STRING", "message": "STRING"}],
  "diagnostics": {"operation_id": "op_…", "adapter_id": "freecad", "duration_ms": 0}
}
```

Failure: `ok=false`, `data=null`, `error={"code": ErrorCode, "message": "safe text", "retryable": bool, "details": {}, "correlation_id": "…"}`.
Invariant: `ok == true` exactly when `error == null`. Messages are safe for users: no stack traces, secrets or filesystem details. Stack traces go to protected logs.

Implemented in `common/results.py` (`ResultEnvelope`, `ErrorInfo`, `Diagnostics`, `Warning`). Success is built with `ResultEnvelope.ok_result(...)` (not `ok()`, because `ok` is the field name); failure with `ResultEnvelope.fail(...)`. Legacy executor reports convert with `from_legacy_result(...)`. See ADR D-011.

## C2 Error codes (stable strings)

`UNKNOWN_OPERATION` · `INVALID_OPERATION` · `INVALID_PARAMETERS` · `MISSING_REQUIRED_PARAMETER` · `CLARIFICATION_REQUIRED` · `PLAN_INVALID` · `CAD_IR_INVALID` · `ADAPTER_NOT_FOUND` · `CAPABILITY_UNSUPPORTED` · `CAD_NOT_INSTALLED` · `CAD_VERSION_UNSUPPORTED` · `LICENSE_UNAVAILABLE` · `SESSION_UNAVAILABLE` · `CAD_PROCESS_FAILED` · `EXECUTION_FAILED` · `EXECUTION_TIMEOUT` · `DOCUMENT_NOT_FOUND` · `DOCUMENT_LOCKED` · `GEOMETRY_VALIDATION_FAILED` · `VALIDATION_FAILED` · `IMPORT_FAILED` · `EXPORT_FAILED` · `EXPORT_UNSUPPORTED` · `APPROVAL_REQUIRED` · `AUTHENTICATION_REQUIRED` · `PERMISSION_DENIED` · `LLM_UNAVAILABLE` · `LLM_OUTPUT_INVALID` · `NOT_FOUND` · `CONFLICT` · `RATE_LIMITED` · `INTERNAL_ERROR`

Each code has a fixed HTTP status (table lives in `common/errors.py`, tested) and a default `retryable` flag. Only transient failures (`EXECUTION_TIMEOUT`, `LLM_UNAVAILABLE`, `SESSION_UNAVAILABLE`, `RATE_LIMITED`) may be retryable.

Implemented in `common/errors.py`: `ErrorCode`, `HTTP_STATUS`, `RETRYABLE_BY_DEFAULT`, `CADError`. The HTTP values are chosen in ADR D-011.

F33 (D-048 addendum 7), any runtime operation that opens or creates a drawing with a detail view: `EXECUTION_TIMEOUT` with `details.reason = techdraw_wait_timeout` and `details.timeout_ms` (TechDraw did not finish the detail view in 10 s); `CAPABILITY_UNSUPPORTED` with `details.reason = techdraw_wait_unavailable` and `details.missing` (this FreeCAD has no PySide6 or no `waitForDone`). Nothing is saved in either case.

F10 (D-021): `APPROVAL_REQUIRED` is returned by `execute` when the plan in the state is not exactly the approved plan (hash mismatch). `CAPABILITY_UNSUPPORTED` also covers an intent the agent cannot execute and an adapter that lacks a planned operation; `VALIDATION_FAILED` ends a run whose measured result differs from the plan (no revision is saved).

F08 (D-019): `LLM_UNAVAILABLE` = provider unreachable, rejected or not configured (`retryable=true` only for transient causes; `details.reason` e.g. `not_configured`). `LLM_OUTPUT_INVALID` = no schema-valid answer after one repair attempt (`retryable=false`, `details.attempts`, `details.problems`). A non-local provider refused by project policy fails with `PERMISSION_DENIED` (`details.reason=external_transfer_not_allowed`).
F36 (1.40, D-078): more values of `details.reason`. `LLM_UNAVAILABLE`, not retryable: `key_refused`, `key_unreadable`, `model_not_found`, `request_rejected`, `account_exhausted`, `unreadable_answer`; retryable: `temporarily_unavailable` (with `details.retry_after_seconds` when the server names a time). `LLM_OUTPUT_INVALID`: `model_refused`, `output_truncated`, `schema_not_met`, each with `details.usage`, because the call is billed. `details.vendor_error` is the vendor's error code, never its text.
F36 (1.41, D-079): `RATE_LIMITED` with `details.reason=budget_exceeded` is **not** retryable: the project's daily model budget does not cover another call; it starts again at 00:00 UTC.

F57 (1.44, D-082): `CAPABILITY_UNSUPPORTED` for a new part, by `details.reason`: `unsupported_shape` = the request asks for a shape or feature that the studio cannot build; `no_shape_named` = it names no shape that the studio can build (until 1.43 this was `unsupported_shape` too); `unsupported_intent` = the request is not something the studio does.

F35 (1.47, D-085): a text that opens as an order to build ("Design an L-shaped bracket 100 mm long.") and names a shape or feature that the studio cannot build is `unsupported_shape` also when the model calls it `unsupported` or a question about documents, or is unsure. Since 1.48 (D-086) also when it is sure of `modify_parameter` or `inspect_document`; a change of a shape that is there ("make the slot wider") stays a change.

F14 (D-025): `AUTHENTICATION_REQUIRED` = missing, malformed, expired or revoked token, or bad credentials (HTTP 401). `PERMISSION_DENIED` = a member whose role lacks the action, or a non-loopback client in local mode (403). A non-member sees another organization's project as `NOT_FOUND`. `RATE_LIMITED` (429, retryable, `details.retry_after_seconds`) on the auth routes.

## C3 Units and coordinates

- Canonical internal units: length mm, angle degrees, area mm², volume mm³, mass kg.
- `Quantity = {"value": number, "unit": "mm"}`. A missing unit is an error, never a default.
- Accepted length units: `mm cm m in ft`. Accepted angle units: `deg rad`. Anything else is rejected.
- Coordinate systems are always stated explicitly in CAD-IR (origin, axes, handedness). Hole positions are only meaningful relative to a stated coordinate system.
- Default tolerances (configurable): linear 0.01 mm, angular 0.01°, volume relative 1e-4. Never compare floats for equality.

Implemented in `common/units.py` (`Quantity`, `parse_quantity`, `LENGTH_TO_MM`, `ANGLE_TO_DEG`). Tolerance defaults live in `common/config.py` (`Tolerances`), overridable via `configs/settings.yaml` and `CADSTUDIO_*` environment variables.

## C4 Identifiers

Prefixed UUIDs: `usr_ org_ proj_ doc_ rev_ conv_ req_ plan_ op_ job_ art_ chg_ imp_ aud_`. F27 adds `wf_ bat_`; F33 adds `drw_` (drawing spec row); F36 adds `llm_` (one model call); F58 adds `ast_` (the id of an assistant token, not the token). Timestamps are UTC ISO-8601. Correlation IDs travel in the `X-Correlation-ID` header and in every log line.

Implemented in `common/ids.py` (`IdPrefix`, `new_id`, `parse_id`, `new_correlation_id`) and `common/logging.py` (`log_context`, `configure_logging`, `redact`). Secret-looking log keys are redacted at any depth (ADR D-011).

## C5 Operation definition and registry

Each registered operation declares: `name` (snake_case), `version` (int), Pydantic parameter model, `risk` (C12), `requires_capabilities` (list), `idempotent` (bool), and a handler. Nothing outside the registry can be executed.

Initial operation names: `create_box` `create_cylinder` `create_sphere` `create_cone` `create_sketch` `add_pad` `add_pocket` `add_hole` `create_fillet` `create_chamfer` `modify_parameter` `inspect_document` `validate_document` `save_document` `export_document`.

_Mapping to names already in the repo (filled by F00, see D-010):_

| C5 name | Existing name in repo | Kind |
|---|---|---|
| `create_box` | `create_box` | creation operation |
| `create_cylinder` | `create_cylinder` | creation operation |
| `create_sphere` | `create_sphere` | creation operation |
| `create_cone` | `create_cone` | creation operation |
| `create_sketch` | `create_sketch` (legacy macro) and the F03 protocol operation of the same name (D-014) | both |
| `add_pad` | new operation `add_pad` (F03, D-014); legacy `create_pad` (new document) and `append_pad` (existing document) stay | C13 protocol operation; legacy kept |
| `add_pocket` | new operation `add_pocket` (F03, D-014); legacy `create_pocket` and `append_pocket` stay | C13 protocol operation; legacy kept |
| `inspect_document` | `inspect_document` (legacy `DocumentManager`) and the F03 typed C15 operation of the same name | both |
| `add_hole`, `create_fillet`, `create_chamfer`, `modify_parameter` | new C13 protocol operations (F04, D-015); no legacy equivalent | C13 protocol operation |
| `validate_document`, `save_document`, `export_document` | none yet | not implemented |
| `create_drawing`, `add_view`, `add_dimension`, `export_drawing` | new C13 protocol operations (F24, D-035); no legacy equivalent. `export_drawing` is read-only on the drawing document (the app writes the file) | C13 protocol operation |
| `inspect_shape` | new C13 protocol operation (F33, D-048 addendum 2); read-only, no parameters; returns the C15 `body` block of a one-solid document, with or without a Body | C13 protocol operation |
| `inspect_shape`, `add_section_view`, `add_detail_view`, `add_annotation`, `set_title_block` | F33 (D-048): new C13 protocol operations; `inspect_shape` is read-only; `add_section_view` and `add_detail_view` carry the naming guard. Implemented: `inspect_shape`, `add_section_view` (stage b), `add_detail_view` (stage c), `add_annotation`, `set_title_block` (stage d). `add_annotation` takes `{kind: "note", text}` (1-200 characters, at most 10 notes) or `{kind: "center_marks", view_id}`; refusal reasons `note_overlaps_view` (also from the three view operations), `too_many_notes`, `view_not_plain`, `already_marked`, `no_holes_to_mark`. `set_title_block` takes `{fields}`: required `title`, `drawing_number`, `revision`, `legal_owner`, `creator`, `document_type`, `date_of_issue`, `source_revision`; optional `general_tolerance`, `material`, `approved_by`; `source_part` and `source_sha256` come from the drawing document and are refused. Typed sheet text outside Windows-1252 is refused (`problems[].reason` = `unsupported_character`, with a `message` that names the character and what works instead). `add_detail_view` takes `{view_id, base_view, anchor: {hole_index}, radius_mm, ratio, label, position}`, all required; `radius_mm` is a number in part mm; `ratio` is 2, 5 or 10, relative to the real part (ISO 5455); one detail per base view; a detail view takes no dimensions (D-048 addendum 3). Its refusal reasons: `label_used`, `base_view_not_plain`, `base_view_has_detail`, `ratio_not_larger`, `hole_not_circle_in_view`, `hole_not_visible`, `radius_too_small`. `add_section_view` takes `{view_id, base_view, cut: {hole_index, axis}, label, position}`, all required; `add_dimension` takes kind `depth` with `hole_index` and no `axis`, on a section view only (D-047 addendum 1). Refusal reasons in `details.reason`: `cut_not_along_hole`, `base_view_not_edge_on`, `label_used`, `section_plane_moved`, `empty_cut`, `hole_not_in_section`, `hole_not_visible`, `kind_not_on_this_view` | C13 protocol operation |
| `create_assembly`, `insert_component`, `place_component`, `add_joint`, `inspect_assembly`, `check_interference` | new C13 protocol operations (F23, D-034); no legacy equivalent. `inspect_assembly` and `check_interference` are read-only | C13 protocol operation |

**F38 (1.53, D-091).** New C13 protocol operations: `create_datum_plane` `{feature_id, plane | on, offset, tilt?: {axis: "x"|"y", angle}}` (first shifted, then turned; from a face `offset` goes out of the part), `add_revolve` and `add_groove` `{feature_id, sketch_id, axis: "sketch_x"|"sketch_y"|"construction_line", angle, reversed?}` (0 to 360 degrees, right-handed about the axis; `construction_line` needs exactly one in the sketch). Nothing here has a default for a dimension or an angle. New optional parameters: `create_sketch.on`; `up_to` in `add_pad` and `add_pocket` (instead of `length` or `through_all`, without `reversed` and `midplane`); `add_hole.placement.on`. New geometry `polyline` (closed; segments `line {end}` and `arc {via, end}`), `slot {start, end, width}`, `rounded_rectangle {origin, width, height, corner_radius}`, and `construction` on any item. New constraints `tangent`, `perpendicular`, `parallel`, `angle` (`name`, degrees), `point_on_object`. A reference to a polyline has `segment`; new parts: `side`, `arc` (slot), `corner`, `south`, `east`, `north`, `west` (rounded rectangle; points on its sides). `modify_parameter` also takes `offset` of a datum plane and the dimensions of the profile of a revolve or groove.

`FaceSelector` (D-090, D-091) = `{normal: "+X".."-Z", at: "max" | "min" | {offset}}`: the planar face with that outward normal that lies furthest in its direction, furthest back, or at that global coordinate (mm). **Exactly one face must match**, when the feature is made and after each change; otherwise `INVALID_OPERATION`, `details` `{reason: "face_not_found" | "face_not_unique", feature_id, matched}`, and nothing is picked or saved. A sketch on a face has the frame of the parallel origin plane (local x, y along positive global axes); a pad on it goes out of the part, a pocket into it. More reasons: `face_not_parallel`, `face_on_sketch`, `face_behind_sketch` (up to a face), `axis_not_unique`, `profile_crosses_axis`, `rule_unreadable`.

**F38 session 2 (1.54, D-092).** New C13 protocol operations, all batched:
- `add_linear_pattern` `{feature_id, features: [id] (1 to 20), directions: [{axis: "X"|"Y"|"Z", spacing, count, reversed?}] (1 or 2, different axes)}`; `add_polar_pattern` `{feature_id, features, axis: "X"|"Y"|"Z" | axis_of: <revolve or groove>, angle, count, reversed?}`; `add_mirror` `{feature_id, features, plane}` (origin or datum plane). `count` is 2 to 200 and **includes the original**; 200 places at most. An angle of 360 gives even steps of angle / count; a smaller one ends on the last copy, steps of angle / (count - 1), right-handed.
- `add_boss` `{feature_id, on: FaceSelector, diameter, height, positions}`: sketch `<id>_sketch`, pad `<id>`.
- `add_hole` also takes one of `counterbore {diameter, depth}` and `countersink {diameter, angle}`, and `thread {size, depth?}` instead of `diameter`. Sizes M2, M2.5, M3, M4, M5, M6, M8, M10, M12, M16, M20, M24, coarse. The bore gets the tapping drill of `cad_engine/schemas/threads.py`; **the thread is data and is not modeled, and the drill values have not been checked against the ISO or DIN text (note `DRILL_NOTE`).** `depth` runs from the face to the flat bottom of the bore. A plain hole is sent and made as before.
- Nothing has a default for a dimension, a count or an angle.
- Only pads, pockets, holes, bosses, revolves and grooves can be repeated (`INVALID_OPERATION`, reason `feature_not_repeatable`). A copy that is not right refuses the operation or the change: `GEOMETRY_VALIDATION_FAILED`, `details` `{validation, feature_id, reason, copies}`, reason `copy_misses_part`, `copy_overlaps`, `copy_loose`, `copy_overhangs` (less foot on the part than the original), `copy_rim_not_whole` (no wall of more than 0.01 mm to an edge or the next rim) or `copy_differs`; copies are numbered from 1 without the original. With `copy_misses_part`, `copies_past_edge` (partly in the material) and `copies_outside` (not in it at all) divide `copies`, and the message says which is which.
- `modify_parameter` also takes: pattern `spacing`, `spacing_2`; boss `height`; hole with an entry or thread `diameter`, `depth`, `counterbore_diameter`, `counterbore_depth`, `countersink_diameter` (only those the hole has). The bore of a threaded hole is refused (`INVALID_OPERATION`, reason `set_by_thread`). What was whole before a change and is not after it is refused (`GEOMETRY_VALIDATION_FAILED`): reason `hole_runs_off` (bore, or rim of a counterbore, countersink or thread), `boss_runs_off`, and for features that a pattern repeats `cut_runs_off`, `pad_runs_off`. A thread that FreeCAD would alter is refused with `thread_altered`; any other stored size, count or angle that the change alters besides the one asked for with `stored_value_altered`, `details.altered` `[{feature_id, parameter, from, to}]`. The limits are rules 1 to 4 of D-092 point 10.

`EdgeSelector` (F04, D-015) picks edges by geometry, never by CAD names. Kinds, evaluated against the solid the feature builds on: `parallel_to_axis` (`axis` X/Y/Z: every straight edge parallel to it; cylinder seam lines never match), `face_normal` (`normal` ±X/±Y/±Z: all edges of the planar faces with that outward normal at the extreme position along it; hole rims in that face match), `bbox_corner` (`x`,`y`,`z` each `min`/`max`: every edge with an end vertex at that bounding-box corner). Optional `expected_count`. Zero matches, or a count different from `expected_count`, fails with `INVALID_OPERATION` and `details.matched` (and `expected`). **By face and by loop (1.56, D-094):** `face` (`on`: `FaceSelector`; every edge of the one face), `loop` (`on`, `loop`: `outer` | `inner`, `diameter` required for `inner` and refused for `outer`: the outline of the one face, or its round opening of that diameter). Not exactly one face: `face_not_found`, `face_not_unique`; no such opening: `loop_not_found`; more than one without `expected_count`: `loop_not_unique` (`INVALID_OPERATION`, `details` `{reason, feature_id, matched}`). `face_normal` is unchanged and takes all faces at the extreme position. **Stored rule (1.55, D-093):** a fillet or chamfer keeps its selector and the number of edges; `modify_parameter` chooses the edges again. `INVALID_OPERATION`, nothing saved, `details` `{reason, feature_id}`: `edge_count_changed`, `edges_not_found` (both with `matched`, `expected`), `edges_moved` (same number, other edges), `edges_not_by_rule` (changed by hand in FreeCAD), `edge_rule_missing` (no stored rule, and FreeCAD lost the edges).

**F38 session 3 (1.57, D-095).** `add_shell` `{feature_id, open_faces: [FaceSelector] (1 to 6), thickness, direction: "inward" | "outward"}`, no defaults; also a C13 batch operation. `INVALID_OPERATION`: `face_not_found`, `face_not_unique`, `face_twice`, and at a change `faces_moved`, `faces_not_by_rule`, `face_rule_missing`, `shell_changed_outside` (with `parameter`: `thickness` or `direction`). `GEOMETRY_VALIDATION_FAILED`: `walls_meet`. `CAPABILITY_UNSUPPORTED`: `shell_not_checkable`. `details` hold `{reason, feature_id}`. `modify_parameter` takes `thickness`. A shell cannot be repeated by a pattern.

Every call carries an `operation_id`. Repeating the same id against the same document revision returns the stored result and creates nothing new.

## C6 CAD-IR v0.1

```json
{
  "schema_version": "0.1",
  "document": {"document_type": "part", "name": "mounting_plate", "units": "mm"},
  "coordinate_systems": [{"id": "cs_plate", "origin": "plate lower-left corner", "axes": "X right, Y up, Z out of plate", "handedness": "right"}],
  "parameters": [{"id": "plate_length", "name": "Plate length", "value": 120, "unit": "mm", "tolerance": null, "source": "user", "confirmed": true, "critical": true}],
  "features": [{"id": "base_sketch", "type": "rectangle_sketch", "inputs": [], "parameters": {}, "depends_on": [], "status": "ready"}],
  "constraints": [],
  "validation_expectations": [],
  "metadata": {}
}
```

- `source ∈ user | extracted | derived | default`. A `critical` parameter may not have `source=default`.
- `feature.status ∈ ready | blocked_missing_parameters | unsupported | executed | failed`.
- Features form a DAG. Cycles and dangling references are rejected.
- Translation marks each feature `native | translated | limited | unsupported`. Unsupported features fail loudly. Nothing is silently substituted.
- CAD-IR does not replace native documents and does not claim lossless representation.

Details fixed in F06 (ADR D-017), implemented in `cad_ir/models/` and `cad_ir/translators/to_operations.py`:
- A feature may carry `coordinate_system` (id) and a computed `blocked_by` list. Status is derived on load, not trusted. `inputs` must be a subset of `depends_on`.
- Feature parameters are literals or `{"ref": "<parameter id>"}`. Supported feature types: `box cylinder rectangle_sketch circle_sketch extrude pocket hole_pattern fillet chamfer`; any other type is `unsupported`.
- Parameter values and tolerances are stored in canonical units (mm, deg). Unknown fields are rejected unless named `x_*` (preserved).
- Mapping: `box`/`cylinder`/`fillet`/`chamfer` native (`create_*`); `rectangle_sketch`/`circle_sketch` -> `create_sketch`; `extrude` -> `add_pad`; `pocket` -> `add_pocket`; `hole_pattern` -> `add_hole` (explicit positions). Failures: `CAD_IR_INVALID`, `CAPABILITY_UNSUPPORTED`, `CLARIFICATION_REQUIRED`.
- JSON Schema: `schemas/cad_ir_0.1.json`.

F23 (D-034): **schema 0.2 is a separate model** `AssemblyIR` (`cad_ir/models/assembly.py`); 0.1 `CADIR` is unchanged and `parse_cad_ir` routes on `schema_version`. Shape: `{schema_version: "0.2", document: {document_type: "assembly", name, units}, components: [{id, source_document, source_revision_id | null, source_sha256 | null, placement: {position_mm [x,y,z] | null, rotation_deg [x,y,z] | null}, grounded, suppressed}], joints: [{id, type: fixed | revolute | slider, component_a, component_b, reference_a, reference_b, suppressed}], metadata}`. A reference is `{kind: "planar_face", normal: "+X".."-Z", extreme: "min" | "max"}` or null. Null values are never defaulted: a grounded component without a full pose, a half pose, or a joint with a null reference is `blocked_by` (`field:placement`, `field:reference_a`) and translation raises `CLARIFICATION_REQUIRED` with `details.missing`. Duplicate ids, unknown endpoints and self-joints are `CAD_IR_INVALID`. Translation order: `create_assembly`, `insert_component` per live component, `place_component` per stated pose, `add_joint` per live joint; suppressed components take their joints with them (listed in `notes`). JSON Schema: `schemas/cad_ir_0.2.json`. Implemented in `cad_ir/translators/assembly.py` (`translate_assembly`).

F38 (1.53, D-091): **schema 0.3 is a part** (`PartIR`, `cad_ir/models/part.py`; `parse_cad_ir` routes on `schema_version`). The document is that of 0.1; 0.1 and 0.2 do not change. More feature types: `sketch` (`geometry`, `constraints`, `plane` | `on`), `datum_plane` (`offset`, `plane` | `on`, `tilt`), `revolve` and `groove` (`axis`, `angle`, `reversed`); `on` for the two 0.1 sketches, `up_to` for `extrude` and `pocket`. A null at any depth blocks its feature, also in an optional field. A dimension without a `name` gets the id of the parameter it refers to. A `plane` that is not an origin plane must name a `datum_plane` feature in `depends_on`. A feature with `on` must depend on the solid feature before it. The first solid may be an `extrude` or a `revolve`; solids stay one chain. JSON Schema: `schemas/cad_ir_0.3.json`. Shell and the face and loop selectors follow in session 3 of F38.

F38 session 2 (1.54, D-092): more 0.3 types: `linear_pattern` (`features`, `directions`), `polar_pattern` (`features`, `angle`, `count`, `axis` | `axis_of`, `reversed`), `mirror` (`features`, `plane`), `boss` (`on`, `diameter`, `height`, `positions`), `hole` (`placement`, `positions`, `diameter` | `thread`, `depth` | `through_all`, `counterbore`, `countersink`, `reversed`). Every id in `features` and `axis_of` must be in `depends_on`. An optional field that is present with the value null blocks its feature (until now it was read as absent, against D-091).

F38 session 3 (1.57, D-095): 0.3 type `shell` (`open_faces`, `thickness`, `direction`), all required; null blocks the feature.

F39 (1.58, D-103), additive; the schema 0.3 does not change. The answer of a model for a whole part is a **draft** (`PartDraft`, `agent_core/drafting/`): data, never CAD-IR. It becomes CAD-IR 0.3 only after the code has compared every value and choice with the words of the request. A value without such words is dropped and asked. `source` of a parameter is `user` for a number of the request or an answer, `derived` for a calculated one, `default` only for an assumed full bolt circle. `metadata` of such a part has `assumed`, `conventions`, `quotes` and `stated` (`[{id, name, text}]`: what was said in words). `validation_expectations` stays empty: the plan holds them (C14).

## C7 CADAdapter

Typed Pydantic request/response models for each method; every method returns a C1 envelope.

`connect(config)` · `disconnect()` · `health_check()` · `get_capabilities()` · `inspect_document(document_ref)` · `execute_operation(operation)` · `validate_document(document_ref)` · `export_document(document_ref, target_format)`

Adapters never contain agent logic. Agent code never imports adapters' vendor libraries.

**Optional capability (F21, ADR D-032):** `DocumentImporter.import_document(name, file) -> ResultEnvelope[dict]` copies an existing native file into the adapter's workspace under `name` so it can be inspected and modified. It is a separate protocol in `cad_adapters/base`, not part of `CADAdapter`. `FreeCADAdapter` and `MockAdapter` implement it; the bridge adapter does not and answers `CAPABILITY_UNSUPPORTED`. Callers check with `isinstance(adapter, DocumentImporter)`.

**Optional capability (F22, ADR D-033):** `GeometryImporter.import_geometry(name, file, source_format) -> ResultEnvelope[dict]` reads a STEP or IGES file into a history-free document (never overwrites; failures are `IMPORT_FAILED` with `details.reason` in `unsupported_format | unreadable | empty | too_large | no_solid | invalid_shape` and leave no document). `FreeCADAdapter` and `MockAdapter` implement it; the bridge does not. `export_document` accepts `STEP`, `IGES`, `STL` and `FCStd` (plus `GLB`); a STEP, IGES or STL result carries `round_trip` (`before` and `after`: `bbox_mm.size`, `volume_mm3`, `solid_count`; `mesh`; `exact`), which callers must re-check.

Implemented in F07 (ADR D-018): `cad_adapters/base/` (`CADAdapter` protocol, `AdapterConfig`, `DocumentRef`, `OperationRequest`, `ExportRequest`, `AdapterRegistry`, `select_adapter`), `cad_adapters/freecad/`, `cad_adapters/mock/`. Methods take typed models: `execute_operation(OperationRequest)`, `export_document(ExportRequest)`, `inspect_document(DocumentRef)`. Before `connect`, every method except `connect`/`disconnect` fails with `SESSION_UNAVAILABLE`.

**Optional capability (F37, ADR D-088):** `BatchExecutor.execute_batch(operations, on_result=None) -> list[ResultEnvelope[dict]]` runs `OperationRequest`s in order and stops at the first failure: one envelope for each step that ran. `on_result(index, envelope)` is called when the result of a step is accepted or has failed; if it raises, the CAD process is killed, the steps not yet accepted leave no files, and the exception goes to the caller. Only `FreeCADAdapter` implements it. A caller batches only when the adapter has the protocol **and** reports `features.batched_runtime`; otherwise it calls `execute_operation` for each step. Records, audit rows and errors are the same both ways.

**Optional attributes (F57, ADR D-070):** `document_adapter_id` and `document_adapter_version` name the adapter that opens a finished document later. `freecad_live` sets them to those of `freecad`; an adapter without them names itself.

## C8 Capability report

Detected at runtime, never hard-coded as universal support.

```json
{
  "adapter_id": "freecad", "adapter_version": "0.1.0", "cad_version": "detected",
  "operations": {"create_box": "native", "add_pad": "native", "add_hole": "native"},
  "features": {"sketch_constraints": true, "assembly": "depends_on_installed_workbench", "drawing": false},
  "formats": {"export": ["FCStd", "STEP"], "import": ["FCStd", "STEP"]}
}
```

F10 (D-021): the FreeCAD report lists export formats `FCStd` and `STEP` (STEP only with the Part module); `export_document` stays `limited` (no IGES, no import).

F22 (D-033): FreeCAD lists export `FCStd STEP IGES STL` and import `FCStd STEP IGES` when the Part module probes true (otherwise `FCStd` only); `features.feature_recognition` is a bool. `export_document` stays `limited` (reason text: STEP and IGES keep geometry only, STL is a mesh).

F23 (D-034): the six assembly operations are `native` only when the probe reports the Assembly workbench and Part, else `unsupported` with a `reasons` entry (and `CAPABILITY_UNSUPPORTED` before any process starts); `features.assembly` is that probe result and `features.assembly_joints` lists `fixed`, `revolute`, `slider` (empty when unsupported).

F24 (D-035): the four drawing operations are `native` only when the probe reports TechDraw and Part, else `unsupported` with a `reasons` entry (and `CAPABILITY_UNSUPPORTED` before any process starts); `features.drawing` is the TechDraw probe result.

F17 (D-028): the report's `features` gains `preview_mesh` (bool). A true value means `export_document(target_format="GLB")` writes a display mesh (not an interchange format, so `formats.export` is unchanged).

Details fixed in F07 (D-018): `CapabilityReport` adds `reasons` (operation -> why it is not native; required for every `limited` or `unsupported` operation). Levels are `native | translated | limited | unsupported`. FreeCAD fills the report from the runtime probe, never from constants.

F33 (D-048): status of the drawing rows. An adapter advertises an item only when its stage is implemented and tested. `tests/unit/test_contract_c8_drawing.py` reads this table and compares it with what the mock and FreeCAD adapters report (FreeCAD with TechDraw present; without it every item is false, empty or `unsupported`).

| C8 item | Status | Stage |
|---|---|---|
| `features.drawing_hidden_lines` | implemented | a2 |
| `features.drawing_dxf` | implemented | a3 |
| `features.drawing_sections` | implemented | b |
| `features.drawing_details` | implemented | c |
| `formats.drawing_export` = `SVG`, `PDF`, `DXF` | implemented | b |
| `operations.inspect_shape` | implemented | b |
| `operations.add_section_view` | implemented | b |
| `operations.add_detail_view` | implemented | c |
| `operations.add_annotation` | implemented | d |
| `operations.set_title_block` | implemented | d |

DXF limit (D-048 addendum 4): the file has no center marks, reported as `report.dxf_omitted_center_marks` and warning `DXF_OMITS_CENTER_MARKS`.

DXF limit (D-062): the file has no view labels, section hatch, cutting-plane lines or detail circles, reported as `report.dxf_omitted_view_graphics` (`<view>:label|hatch|cut_line|detail_circle`) and warning `DXF_OMITS_VIEW_GRAPHICS`, on both adapters. The callout leader is in the file, as lines on the layer of the view.

DXF limit (D-063): hidden edges are solid lines in the file, reported as `report.dxf_solid_hidden_edges` (view ids) and warning `DXF_HIDDEN_EDGES_SOLID`, only when the drawing has hidden edges, on both adapters.

DXF limit (D-048 addendum 5): the file has no title block (TechDraw writes the DXF, the app draws the title block). Every DXF export has `report.dxf_title_block: false` and warning `DXF_OMITS_TITLE_BLOCK`, on both adapters.

DXF limit (D-048 addendum 1): the file omits hole position dimensions, reported as `report.dxf_omitted` and warning `DXF_OMITS_DIMENSIONS`. `create_drawing.projection` and `add_view.show_hidden` are required parameters on both adapters (stage a1).

F57 (D-070): adapter `freecad_live` reports `create_sketch`, `add_pad`, `add_pocket`, `add_hole`, `create_fillet`, `create_chamfer` and the three read operations as the headless FreeCAD adapter does; every other operation is `unsupported` with a reason; `features.live_window` is true. `get_capabilities` fails with `SESSION_UNAVAILABLE` when the window has gone, so a plan is refused before approval.

F37 (D-088): `features.batched_runtime` (bool) is true for `freecad` and false for every other adapter. The bridge sets it to false in the report it passes on.

## C9 Agent request lifecycle

`received → classified → needs_clarification ⇄ classified → planned → awaiting_approval → approved | rejected → executing → validating → (recovering → executing)* → completed | failed | cancelled`

F10 (D-021) implements the lifecycle in `agent_core/graph/`: `needs_clarification` pauses in `clarify`, `awaiting_approval` pauses in `approval`; `rejected` ends without execution; `recovering` returns to `executing` at most 2 times per step and 3 per run. Approval is valid only for the plan hash that was shown. A `modify_parameter` request whose values are all already there goes from `classified` to `completed` without a plan or approval (1.37, D-074). A `knowledge_question` (1.46, D-084) goes from `classified` to `completed` with an `answer` (C20), without requirements, plan, approval or CAD. So does a plain question that the classification calls `unsupported` (1.47, D-085), when the project has documents, no drawing is attached and no assistant asks; its `intent` stays `unsupported`. In every other case it fails with `CAPABILITY_UNSUPPORTED` as before. A plain question without a digit or a word of a change that the classification calls `modify_parameter` is a `knowledge_question` (1.48, D-086).

Names of new parts (1.43, D-081): `create_box`, `create_cylinder` and `create_mounting_plate` use a name that the request says ("named X", "called X", "name it X", "call it X", "with the name X"). A name that is taken, not allowed or not clear, or a naming word in another form, is a question with `field: "document_name"` and free names in `choices`. Without a name there is no question.

Whole parts (1.58, F39, D-103), additive. The names and the path of the three existing shapes do not change. `create_part` is an intent that only code can set: no model is told of it. Code sets it when the model of the project is released (`whole_parts`, C24), no drawing is attached, and the request names one new part that the existing shapes would refuse. Otherwise such a request is refused as before (C2, `unsupported_shape`).
- **Lifecycle:** as above. `classified` → a draft by the model, at most one correction → `needs_clarification` ⇄ checks by code → `planned` → `awaiting_approval` (always, C12). A question has the field `<feature>.<key>` of the draft; an `edit` takes the same names or the parameter ids of the plan. Answers and edits go through the same checks and are never sent to a model.
- **Plan:** `parameters[]` may have `text` (said in words, `value` is null) and the plan may have `conventions[]` (shown without a tick; the web app asks for a tick at each sentence of `assumptions`; this is a rule of the web app only, the server checks the plan hash and the role and neither checks nor stores ticks (1.59, D-101, D-103)). `expectations[]` may have `axis` and `holes[]` (C14). All of these are **left out when empty**, so the hash of every other plan stays the same.
- **Errors:** `CAPABILITY_UNSUPPORTED` with `unsupported_shape` for what a draft cannot say; `PLAN_INVALID` with `details.checks` when the draft is still faulty after the correction; `CLARIFICATION_REQUIRED` after three rounds of questions, as for the other shapes.

## C10 Job events

`queued · started · progress · approval_required · validation_started · completed · failed · cancelled`, each with `job_id`, monotonically increasing `sequence`, UTC `timestamp` and a small `payload`.

Job kind `drawing_intake` (F34, D-083): see C19. Job kind `knowledge_ingest` (F35, D-084): see C20.

Implemented in F13 (ADR D-024), `backend/app/jobs/`: job statuses are `queued started approval_required needs_clarification completed failed cancelled` (`needs_clarification` has no event; it is a `progress` event with `payload.phase="clarification_required"`). Sequence starts at 1 and has no gaps. `queued` and `started` are written once; a resumed run writes `progress {phase: "resumed"}`; `progress` payload is `{node, status}`; `approval_required` carries `plan_hash`; `validation_started` follows a successful execute step; `completed` carries `request_status`, `validation_status`, `revision_id`, `artifact_count` (or `outcome: "rejected"`); `failed` carries the public `error`; `cancelled` carries `reason`. **A CAD process that is left (1.51, D-088 point 9a):** when it was stopped but could not be ended, `cancelled` and `failed` also carry `process_left: true` and `process_id` (a number on the computer where FreeCAD runs), and `cancelled` carries `message`, the text for the user; `failed` has its text in `error.message`. Otherwise these fields are absent, never `null` or `false`. Stream: WebSocket `/api/v1/ws/jobs/{job_id}?after=<sequence>` or `GET /projects/{pid}/jobs/{job_id}/events?after=<sequence>`.

## C11 API conventions

Base `/api/v1`. JSON only. Errors: `{"error": {"code", "message", "correlation_id", "retryable"}}`. Pagination: `?limit=&cursor=` → `{"items": [], "next_cursor": null}`. `Idempotency-Key` header on job and request creation. All resources are project-scoped and authorized server-side.

Implemented in F12 (ADR D-023), `backend/app/api/` and `backend/app/services/`: the envelope has exactly those four keys (no `details`) and applies to `/api/v1` only; legacy routes keep `{"detail": ...}`. `limit` is 1-200 (default 50); the cursor is the last returned key. `Idempotency-Key` is 1-128 characters of `A-Za-z0-9._:-`, scoped per project; a replay answers 200 with `Idempotent-Replay: true`, the same key with another body is `CONFLICT`. The correlation id is taken from `X-Correlation-ID` when it matches `[A-Za-z0-9._-]{8,64}`, else generated, and is always returned in the same header. Route list: CODEMAP, schema: `docs/openapi.json`.

F22 (D-033): `POST /projects/{pid}/documents/{name}/import` takes `?format=fcstd|step|stp|iges|igs` (default `fcstd`, the old behavior). `step` and `iges` bodies are raw files; the answer adds `provenance` (`feature_history: "none"`), `recognized` and `limits`; a failed import is `IMPORT_FAILED` (422) and creates no document, revision or leftover file. `POST .../{name}/export` takes `format` `FCStd|STEP|IGES|STL`; the three interchange formats answer `export_id`-style `download_url`, `sha256`, `size_bytes`, `round_trip` (recomputed by the app; failure is `EXPORT_FAILED` and nothing is served) and `limits` (`keeps`, `loses`, `exact`, `mesh`, `summary`). `GET .../{name}/exports/{export_id}/download` (`art_<32 hex>`, checksum verified, `DOCUMENT_DOWNLOAD` action). `GET .../inspect` adds `provenance` and, for geometry-only documents, `recognized`.

F18 (D-029): added routes `GET .../documents/{name}/revisions/diff`, `POST .../revisions/{rev}/rollback`, `GET /projects/{pid}/audit`, `GET /organization`, `POST /organization/members`, `PATCH /organization/members/{user_id}`, `GET /diagnostics/environment`; project and document views carry `role`; actions `document.rollback`, `audit.read`, `member.read`, `member.manage`. No existing shape changed.

F57 (1.39, D-077): `POST .../documents/{name}/revisions/{rev}/show` opens a saved revision in the FreeCAD window, in a tab of its own; the project does not change. Needs `request.create` and `document.download`. Answer `{document, number, shown}` with `shown` = `new_tab` or `already_open`. `CAPABILITY_UNSUPPORTED` (`details.reason = not_made_here`) for a document that the studio did not make, `SESSION_UNAVAILABLE` while the live view is off or FreeCAD cannot be reached.

F57 (1.44, D-082): the `error` of a failed request (`{code, message, retryable}`) has an optional `reason` in the request view, the job view and the `failed` event. Only `unsupported_shape` and `no_shape_named` (C2) are sent, both with `CAPABILITY_UNSUPPORTED`; otherwise the field is absent, never `null`. Clients must accept values they do not know. The error envelope of HTTP answers keeps its four keys.

F17 (D-028): `GET /projects/{pid}/requests/{rid}/artifacts/{aid}/preview` serves the preview mesh (`model/gltf-binary`, header `X-Preview-Sha256`). Artifact views carry `preview_url`, `source_artifact_id`, `triangle_count`, `bounds_mm`, `units`, `up_axis`; artifact kinds are `native_revision`, `step`, `preview_mesh`. Since 1.38 (D-075) a finished `modify_parameter` request that saved a revision carries `native_revision` (the stored revision) and `preview_mesh` too, one mesh file per revision; without a mesh the report's `limitations` say "No 3D preview: ..." and the change stays saved. The views of `/changes` are unchanged. Since 1.39 (D-077) `limitations` may also say "Not shown in FreeCAD: ..." or "Shown in a new tab in FreeCAD, because ..." when the request used `freecad_live`; the change is saved in both cases.

F14 (D-025): every `/api/v1` route needs `Authorization: Bearer <access token>` except `GET /health`, `POST /auth/register`, `/auth/login` and `/auth/refresh`; routes are `/auth/{register,login,refresh,logout,me}`. In local mode (`CADSTUDIO_AUTH_MODE=local`) loopback clients need no token. Actions per role: `backend/app/auth/permissions.py`.

F57 (D-070): `GET /adapters` lists `freecad_live` with `enabled` (the server has `CADSTUDIO_LIVE_HOME` set), `available` and, when that is false, `reason` (a text for the user).

F58 (1.42, D-080): `GET /assistant-tokens`, `POST /assistant-tokens` (`{name, organization_id?}`; 201, the only answer with `token`, `Cache-Control: no-store`), `DELETE /assistant-tokens/{id}` (204): the caller's own tokens, views `{id, name, organization_id, status: active|expired|revoked, created_at, expires_at, revoked_at, last_used_at}`. A token (`cas_...`, 90 days) goes in `Authorization: Bearer` and acts as its user, in one organization, for `project.read`, `document.read`, `request.read`, `request.create`, `request.clarify` and `job.read`, on the routes in `ASSISTANT_ROUTES` (`backend/app/auth/assistants.py`). Every other route and every WebSocket is `PERMISSION_DENIED`, also a route added later. An assistant answers only requests it proposed itself, and cannot choose a conversation, a drawing, or a CAD system other than the default and `freecad_live`. Local mode refuses the tokens (`INVALID_OPERATION` at creation, `PERMISSION_DENIED` at use). Request views and the request list have `proposed_by {kind: "assistant", id, name} | null`; document views have `head_revision_number` and `validation_status`; `GET .../inspect` has `features[{id, operation}]`, the features that the studio made up to that revision (empty for an import).

## C12 Risk and approval policy

| Risk | Examples | Approval |
|---|---|---|
| `read` | inspect, validate, export copy | none |
| `low` | create a new isolated document or preview | per mode: may auto-run when the user enabled low-risk auto-run |
| `modify` | edit an existing document | always |
| `high` | assembly-wide change, batch run, overwrite, external file transfer | always, with explicit confirmation |

Any plan that contains an assumed or unconfirmed critical parameter requires approval and shows the assumption.

A request that an assistant proposed always requires approval by a person, whatever its risk and also with low-risk auto-run (F58, D-080).

When a new part gets another name than the request said, the plan has a line about it in `limitations`, so it is part of the approved plan hash (1.43, D-081).

F24 (D-035): `export_drawing` is `read`; `create_drawing` (a new document) is `low`; `add_view` and `add_dimension` only extend that new drawing (`low`). No drawing operation edits an existing part. No agent planner uses them yet.

F23 (D-034): `inspect_assembly` and `check_interference` are `read`. A plan that starts with `create_assembly` (a new assembly document) is `low`. A plan that inserts, places or joins components in an **existing** assembly is `high` (assembly-wide change): approval is always required, with explicit confirmation. Rule in `engineering/assembly_engine/risk.py`; no agent planner uses it yet.

A new part of the intent `create_part` always requires approval by a person, also with low-risk auto-run, although it is a new document with risk `low` (1.58, F39, D-103). The three existing shapes keep the rule of the table.

## C13 Executor ↔ FreeCAD runtime protocol

The app writes `request.json`, launches the FreeCAD runtime script with a timeout, and reads `response.json`, all inside a per-run temp directory under the workspace.

```json
// request.json
{"protocol_version": 1, "operation_id": "op_…", "operation": "create_box", "params": {}, "document_path": "…", "workspace_root": "…"}
// response.json
{"protocol_version": 1, "ok": true, "data": {}, "error": null, "warnings": [], "diagnostics": {}}
```

A missing, unparsable or schema-invalid `response.json` is `CAD_PROCESS_FAILED`, even when the exit code is 0.

**Drawing exports (F33, D-048 addendum 11).** `export_drawing` is refused only when a C14 check is `fail`: `GEOMETRY_VALIDATION_FAILED`, `details.failed_checks`, `details.validation`, and no file is left. With `warn` and no `fail` the file is written, `ok` is true and `data.validation.status` is `warn`. Before 1.18 no drawing check could warn.

Details fixed in F02 (ADR D-013): the request path is passed in the environment variable `CADSTUDIO_REQUEST_FILE` (FreeCAD opens argv entries as documents); `request.json` has an optional `tolerances` object; the runtime script is `cad_engine/runtime/freecad_runtime.py`; app side is `cad_engine/executor/primitives.py` (`PrimitiveExecutor`), `protocol.py`, `process.py`. F03 (D-014) adds optional `source_document_path` (existing document in the workspace, opened but never saved) for modeling operations, which write a new document at `document_path`; `inspect_document` ignores `document_path`, writes nothing. F07 (D-018) adds the read-only operation `probe_runtime` (no document; `data` = `freecad_version`, `modules` {part, sketcher, partdesign, techdraw, assembly}); it is reachable only through `PrimitiveExecutor.probe_runtime()`. F10 (D-021) adds the read-only operation `export_step` (source document in the workspace -> `<workspace>/exports/<name>.step`; the runtime re-reads the file and compares volume; `EXPORT_FAILED` otherwise); it is reachable only through `PrimitiveExecutor.export_step`. F17 (D-028) adds the read-only operation `export_preview` (source document in the workspace -> `<workspace>/previews/<name>.glb`, mm, Z up; `params.max_triangles`, default 200000; over the limit: `EXPORT_FAILED`, `details.reason=preview_too_large`); reachable only through `PrimitiveExecutor.export_preview`. F22 (D-033) adds `export_geometry` (params `format` STEP|IGES|STL, optional `mesh_volume_relative`; `export_step` is kept as its STEP form; writes `<workspace>/exports/<name>.<ext>`, never overwrites, re-reads the file and returns `round_trip`; a failed check deletes the file) and `import_geometry` (params `format` STEP|IGES; `source_document_path` is the geometry file inside the workspace, `document_path` the new `.FCStd` with one `ImportedShape` object and `doc.Meta` `cadstudio_feature_history=none`; reachable only through `PrimitiveExecutor.import_geometry`). F23 (D-034) adds the assembly operations `create_assembly` (no source), `insert_component`, `place_component`, `add_joint` (read the source assembly, write a new document like the F03 chain; params in `cad_engine/schemas/assembly.py`) and the read-only `inspect_assembly` and `check_interference` (write nothing). Part documents are read from `<workspace>/documents/<name>.FCStd` and never modified. They reach the runtime only through `PrimitiveExecutor.execute` (`ASSEMBLY_OPERATIONS`). A joint whose measured connectors do not coincide after the solve is a failed C14 check, so the call is `GEOMETRY_VALIDATION_FAILED` even when the solver code is 0. F24 (D-035) adds `create_drawing` (new document; reads the part `<workspace>/documents/<params.source_document>.FCStd`, never modifies it), `add_view`, `add_dimension` (read the source drawing, write a new document like the F03 chain; params in `cad_engine/schemas/drawing.py`; `scale` must be a number, the runtime refuses `auto`) and the read-only `export_drawing`, whose runtime answer is `{drawing, source_model, source_changed, expected_views}`: the app (`PrimitiveExecutor._finish_export_drawing`) verifies it, writes `<workspace>/exports/<name>.<svg|pdf>` (never overwrites), re-reads the file and returns `{format, file, size_bytes, sha256, validation, report}`; any failed check deletes the file and the call is `GEOMETRY_VALIDATION_FAILED` with `details.validation`. They reach the runtime only through `PrimitiveExecutor.execute` (`DRAWING_OPERATIONS`). A run with exit code 0 and `ok: true` is still a failure unless the C14 report passes and the document file exists.

**Runtime package (F37, D-087).** The runtime is the package `cad_engine/runtime/cad_runtime`; `cad_engine/runtime/freecad_runtime.py` is the entry script on the command line and gives out the names of the package. The app sets two variables for each process: `CADSTUDIO_REQUEST_FILE` and `CADSTUDIO_RUNTIME_PATH`, the folder that holds the package. Neither is inherited: a value in the environment of the app is never passed on. The package imports only FreeCAD's modules and the standard library, in Python 3.11 syntax. The protocol version stays 1. for a single call.

**A process that is left (1.51, D-088 point 9a), single calls and batches.** If a stopped process is still alive after the last wait, `EXECUTION_FAILED` (`reason: cancelled`) and `EXECUTION_TIMEOUT` have the fixed texts of `common/cancellation.py`, and `details` has `process_left: true` and `process_id`. The request and the answer of the runtime do not change.

**Protocol v2: a chain of steps in one process (F37, D-088).** For a single call v1 stays as it is.

```json
// request.json
{"protocol_version": 2, "workspace_root": "…", "tolerances": {"linear_mm": 0.01, "volume_relative": 0.0001},
 "steps": [{"operation_id": "op_…", "operation": "add_pad", "params": {}, "document_path": "…", "source_document_path": "…"}]}
// results.jsonl, one line per finished step, flushed; the last line says that the run came to its end
{"step": 0, "response": {"protocol_version": 1, "ok": true, "data": {}, "error": null, "warnings": [], "diagnostics": {}}}
{"end": true}
```

- 1 to 200 steps. Both models are closed: an unknown field, an operation that is not batched, a value that is not plain JSON data, or a path outside `workspace_root` is refused, by the app and again by the runtime. Batched are only Body and drawing operations that write a document (`BATCH_OPERATIONS`); primitives, assemblies, inspection and export are single v1 calls.
- Every step writes its own new document. The document stays open only when the next step reads exactly the file this step wrote. The line of a step is written after its document was closed or kept, and after TechDraw was waited for.
- The run stops at the first failure. A result is accepted when it passes the v1 checks; then it gets its idempotency record. The last result is accepted only after `end` and exit code 0. Otherwise the first step without an accepted result is `CAD_PROCESS_FAILED` with `details.step` (its index in the call). A half-written last line is ignored.
- The time limit is that of a single call (`timeout_seconds`, lowered by `use_call_timeout`), counted for each step from the result before it; for the last step it includes the end of the process, as in v1. After a cancel, a time limit, a crash or an exception of the caller the accepted steps stay, and the files of the others are removed.

## C14 Validation report

```json
{
  "status": "pass | fail | warn",
  "checks": [{"id": "bbox_x", "type": "dimension", "expected": 120, "measured": 120.0, "tolerance": 0.01, "unit": "mm", "status": "pass", "message": ""}]
}
```

Implemented in the runtime's `validate_object`. Check ids for primitives: `object_exists`, `recompute_ok`, `shape_present`, `shape_valid`, `solid_count`, `bbox_x`, `bbox_y`, `bbox_z`, `volume`.

F03 adds: sketch checks `sketch_solved`, `sketch_no_conflicts`, `sketch_no_redundant`, `sketch_no_malformed`, `recompute_ok`; pad/pocket checks `recompute_ok`, `shape_present`, `shape_valid`, `solid_count`, `volume_added` (pad) and `volume_removed` (pocket); inspection checks `feature_state_<id>`, `solid_count`, `shape_valid`. A sketch that is merely under-constrained is not a failed check: it returns the warning `SKETCH_UNDER_CONSTRAINED` and `solver.fully_constrained=false` (D-014).

F04 adds: `add_hole` checks `hole_count`, `hole_diameter_<k>`, `hole_position_<k>` (measured from the resulting shape, not from the request) and, for blind holes, `hole_volume`, besides the pocket checks; `create_fillet`/`create_chamfer` check `recompute_ok`, `shape_present`, `edge_count`, `shape_valid`, `solid_count`, `volume_removed`; `modify_parameter` checks `recompute_ok`, `parameter_applied`, `shape_present`, `sketch_solved`, `shape_valid`, `solid_count`.

CH-2 (1.52, D-089): `hole_count` of `add_hole` no longer compares the totals of the part. `expected` is the number of requested positions, `measured` those with at least one bore that was not there before (one position can give several bores). It also fails when a new bore appears anywhere else or an earlier one is gone. A piece of an earlier bore, cut by the new hole, is not new.

D-073 adds (1.36): when the length of a pad changes, `modify_parameter` moves the sketches of the cuts that start on its top face. One check `sketch_on_face_<sketch>` per moved sketch (height in mm, C3 tolerance), and `moved_sketches: [{sketch_id, from_mm, to_mm}]` in the result, absent when none moved. `affected_features` does not list a moved sketch.

F10 adds the plan-expectation report (`agent_core/execution/measure.py`), same shape as above plus the check status `unmeasured` (a value the adapter could not measure; it makes the overall status `warn`, never `pass`). Check ids: `exp_bbox_x|y|z`, `exp_solid_count`, `exp_hole_count`, `exp_hole_diameter`, `hole_<k>_center` (expected and measured are `[x, y]` mm in the plate frame). A saved revision stores the combined report (`validation_status`).

F38 adds (1.53, D-091): `create_datum_plane`: `plane_position` (mm), `plane_normal` (degrees). `add_revolve`, `add_groove`: `turned_volume` (the whole turned profile against area x way of the centroid) and `volume_added` / `volume_removed`, whose `expected` is exact: a tool calculated apart from PartDesign, less what it shares with the part. `add_pad` / `add_pocket` with `up_to`: the same exact volume and `end_on_face` (mm). `modify_parameter`: one `follows_face_<id>` for each sketch or datum plane with a face rule and one `end_on_face_<id>` for each length up to a face; result `moved_planes: [{feature_id, normal, from_mm, to_mm}]`, absent when none moved. As with `moved_sketches`, `affected_features` does not list a moved plane.

F38 session 3 adds (1.55, D-093): `edges_by_rule_<id>` (count of the edges that the rule gives and the feature has).

F38 session 2 adds (1.54, D-092). Patterns and mirror: `copies_in_part`, `copies_apart`, `copies_attached`, `copies_on_face`, `copies_rim_whole` (lists of wrong copies), `pattern_volume`, `copies_like_original` (difference in mm^3 between the solid and copies calculated apart from FreeCAD's pattern), `pattern_valid`, `pattern_solids`. `add_boss`: `boss_volume`, `boss_on_face_<i>`, `boss_diameter_<i>`, `boss_height_<i>`, `boss_position_<i>` (mm between the measured axis and the place in the request). `add_hole` with an entry or thread: `volume_removed` with an exact expected value, `counterbore_diameter_<i>`, `counterbore_depth_<i>`, `countersink_diameter_<i>`, `countersink_angle_<i>`, `rim_whole_<i>` (measured: the wall in mm, 0 when touched or cut), `places_apart_<id>`, `thread_as_requested`, `thread_depth_<i>`. After each `modify_parameter`: the pattern checks again with the suffix `_<id>`, `hole_sizes_<id>`, `hole_volume_<id>`, `thread_depth_<id>`, `thread_kept_<id>`, `other_values_kept`, `places_apart_<id>` (holes and bosses), `bores_whole_<id>`, `cut_whole_<id>`, `boss_whole_<id>`, `pad_whole_<id>`.

F38 session 3 adds (1.57, D-095). `add_shell`: `shell_valid`, `shell_solids`, `shell_outer_size` (mm), `wall_min`, `wall_max` (mm, measured behind every kept face), `cavity_volume`, `shell_like_request` (mm^3 between the solid and walls calculated apart from FreeCAD). After a change the same ids with `_<feature id>`.

Validity is geometric only. The report never states or implies safety, compliance or manufacturability.

F23 adds: assembly checks `recompute_ok`, `assembly_present`, `component_count`, `component_linked_<id>`, `component_grounded_<id>`, `component_placed_<id>`, `component_rotated_<id>` (expected and measured pose, tolerance C3), `joint_count`, `joint_references_set_<id>`, `solver_ok` (passes only for solver code 0; a non-zero code or an unsolved assembly is a failed check with an explicit message), `joint_satisfied_<id>` (fixed and revolute: connector gap in mm after the solve, tolerance 0.01), `joint_axes_<id>` (connector axes parallel), `grounded_placed_<id>`. F32 adds (D-044) `joint_faces_<id>`: after the solve, measured from the two selected faces themselves and never from the joint's stored connector frames: the outward normals are anti-parallel (dot -1 within 1e-6) and, in mm with tolerance 0.01, the face centres coincide (`fixed`, `revolute`) or differ only along the normal (`slider`); a face that cannot be measured is a failed check. It does not check the rotation about the normal. The solver code is never the only evidence: FreeCAD 1.1.4 returned 0 for a joint that could not hold. The report states geometry only.

F24 adds: drawing checks `drawing_present`, `source_linked`, `source_solid_count`, `view_count` (expected equals actual), `view_<id>_scale` (stored scale equals the sheet scale within 1e-6), `view_<id>_scale_measured` (drawn width over model width, relative 1e-3, orthographic views), `view_<id>_visible_edges` (more than zero), `sheet_fit_<id>` (view box inside the frame above the title block), `dimension_present_<id>`, `dimension_valid_<id>`, `dimension_value_<id>` (drawing vs the part's own measurement, tolerance C3 0.01 mm), `dimension_geometry_<id>` (label vs its drawn points), `dimension_expected_<id>` (only when the request gave `expected_mm`), `export_nonempty` and `export_reread` (SVG parses and holds every dimension text; PDF has `%PDF-`, `%%EOF`, a valid `startxref`, one page and every dimension text). The report states geometry only.

F33 stage d (D-048 addendum 4): `view_<id>_center_marks`. `expected.marks` is the number of holes the F22 recognizer reports that the view shows as circles; `measured` is read from the saved SVG (`marks`, `misplaced`, `missing`, `largest_offset_mm`), tolerance 0.05 sheet mm. The marks are placed from `_measure_holes`. Both rules read the same solid: the check proves the marks are drawn at the measured centers, not that the measurement is right.

F33 (D-048): C14 check ids added: `view_<id>_from_brep`, `section_<id>_hatch_area`, `detail_<id>_scale_measured`, `dxf_reread`. The ids `projection_arrangement`, `projection_symbol_present`, `views_inside_sheet`, `views_no_overlap`, `titleblock_fields` and `pdf_vector_only` were added in F33 2g. `section_<id>_hatch_area` (stage b) compares three areas in mm2, each pair within 1 %: `expected` (slice of the solid), `measured.edges` (area enclosed by the section view's own edges in the saved file, the independent method) and `measured.hatch` (the drawn hatch; it comes from the same slice as `expected`, so it only proves the hatch was drawn and saved correctly). `detail_<id>_scale_measured` (stage c): `expected` is the declared ratio; `measured.ratio_from_part` (drawn hole in the detail against the part) and `measured.ratio_from_base` (against the base view, times the sheet scale) must each be within 1 % of it, and `measured.circle_offset_mm` (detail circle against the hole's position in the part, sheet mm) within 0.05. It also fails when the ratio is not printed or the detail shows something the base view does not. TechDraw's `Scale` and `AnchorPoint`, which place the view, are not read by the check. For a detail view `view_<id>_scale` compares with the declared ratio, not the sheet scale. Both checks are measured on the SVG form of the drawing, also for a PDF or DXF export.

F33 stage e (D-050): `hole_<k>_hidden`, one per hole along Z that the plan skips because the top view cannot show it. `expected` is `[]`; `measured` lists the top views whose saved SVG has a circle with that hole's center and diameter. Any such circle fails the export. Declared from rays on the solid (`visible_from`), checked against TechDraw's own hidden-line removal. Not checked for a hole whose circle is drawn by a separate, visible bore on the same axis (1.52, D-089). Only a declared skip excuses a missing dimension; `dimension_present_<id>` still fails for every other one.

F33 Step 4 (D-048 addendum 8): `dimension_labels_clear`, one per SVG or PDF export of an F33 drawing. `expected` is `[]`; `measured` lists `[dimension group, other group]` for each dimension label box that meets a cutting-plane line, its arrows or letter, a detail circle's letter, or another dimension label. Status `pass` or `warn`, never `fail`; the report's status is then `warn`. Text widths are estimates. Not made for DXF. On a grouped drawing (D-056) it also lists a label that another dimension's line passes through.

F33 projection (D-057): `projection_arrangement` also runs on a sheet without a title block when `projection_stated` is true. `expected` and `measured` have `top` and `side`, or `top`, `right` and `left` when both side views exist. On `fail` the export is refused with `GEOMETRY_VALIDATION_FAILED`, and the error's `message` names the stated and the drawn projection, the views and how to fix it.

F33 grouped callouts (D-056): `dimension_holes_<id>`, one per grouped dimension: the holes it stands for against the plan made again from the measured part. `callout_count_<id>`, one per grouped diameter and SVG or PDF export: `expected` is the count printed in the SVG, `measured` the circles of that diameter at the places of its holes. Both `fail` on a difference. `callout_count_<id>` reads the same measured holes as the planner, so it is not fully independent. `dxf_reread` looks for a callout as a whole; its count never stands for a dimension.

**Status of a drawing report (D-048 addendum 11):** `fail` when any check is `fail`, else `warn` when any check is `warn`, else `pass`. Only `fail` refuses the export (C13). A caller shows a `warn` to the person; it never turns it into `pass`.

F39 adds (1.58, D-103), in the plan-expectation report of a `create_part` plan only. The numbers are worked out from the checked draft by arithmetic (`agent_core/drafting/measures.py`), never by a model. Expectation types and their checks:
- `bbox_x|y|z`, `solid_count`: as before (`exp_bbox_x` ...).
- `hole_group`: the holes of one diameter along one axis. The expectation has `expected` (diameter in mm), `axis` (`X`, `Y` or `Z`) and `holes[]` `{at: [x, y, z], depth}`, where `at` is the lower end along the positive axis, as in C15. Checks: `exp_holes_<g>_count`, and for each hole `exp_holes_<g>_<k>_place` (`[x, y, z]`, type `hole_place`) and `exp_holes_<g>_<k>_depth` (type `hole_depth`). A counterbore, each wall of a hollow part and the hollow of a round part count as they are measured: as bores of their own.
- `hole_total`: the number of all holes, so that one too many is found.
- `volume`: mm^3, tolerance `volume_relative` of C3, measured from the inspection of the saved document only.
- **Not worked out:** `expected` is null, for example for holes that cross, a hole in a rounded edge, or the outer size (`outer_size`). The check is then `unmeasured`, like a value that the inspection does not give. It makes the report `warn` and is never `pass`. `expected_outputs` of the plan says so before the approval.

## C15 Inspection model

Finalized in F03 (D-014). `inspect_document` returns, in `data`:

```json
{
  "body": {"id": "Body", "tip": "cut_pocket", "solid_count": 1, "volume_mm3": 95000.0,
           "bounding_box_mm": {"min": [0,0,0], "max": [120,80,10], "size": [120,80,10]}},
  "features": [
    {"id": "base_sketch", "name": "base_sketch", "type": "sketch", "upstream": [], "state": "valid", "message": "",
     "parameters": {"plane": "XY", "plane_offset_mm": 0.0, "geometry_count": 4, "constraint_count": 12,
                    "dimensions": {"plate_length": 120.0}, "solver": {"solved": true, "fully_constrained": true,
                    "degrees_of_freedom": 0, "conflicting": [], "redundant": [], "malformed": [], "solve_code": 0}}},
    {"id": "base_pad", "name": "base_pad", "type": "pad", "upstream": ["base_sketch"], "state": "valid", "message": "",
     "parameters": {"type": "Length", "length_mm": 10.0, "reversed": false, "midplane": false}}
  ],
  "validation": {"status": "pass", "checks": []}
}
```

- `features` is the Body's feature order. `id` is the stable handle (the FreeCAD object name; the same id the operation request used). `type` is `sketch | pad | pocket | datum_plane`, or the lower-cased CAD type for anything else.
- `upstream`: a sketch lists its datum-plane support (standard origin planes are not features); a pad or pocket lists its profile sketch, then the previous feature it builds on.
- `state` is `valid` or `error`; `message` says why. A sketch is in `error` when its solver does not solve.
- `body.volume_mm3` / `bounding_box_mm` are `0` / `null` while the Body holds no solid. Units mm, mm^3.
- The model is typed and stable; raw CAD dumps are never returned. Selection of geometry in operations uses criteria (`EdgeSelector`), never CAD-internal names.
- F04 (additive): `body.holes` lists holes measured from geometry (concave full-circle cylindrical faces): `{"diameter_mm", "center_mm": [x,y,z] (axis point at the lower end), "axis": [x,y,z] (first non-zero component positive), "depth_mm"}`. Feature `type` also takes `fillet` (`parameters.radius_mm`) and `chamfer` (`parameters.size_mm`), each with `upstream` = the feature it builds on. A hole is two features: sketch `<id>_sketch` and pocket `<id>`.
- F33 (2026-12-23, defect F33-HOLE-Z closed): `body.holes[].center_mm` is now really the axis point at the lower end, as the line above says. Before, the position **along the hole axis** was wrong (it left out where the cylinder starts); the position across the axis, `diameter_mm`, `axis`, `depth_mm` and the order of the list were right and have not changed. For a hole along X or Y the corrected number is `center_mm[0]` or `[1]`. The schema is unchanged. Values saved earlier are not rewritten.
- CH-2 (1.52, D-089, defect F33-HOLE-MERGE closed): bores with one axis and one diameter are one hole only when their walls touch (0.05 mm); otherwise each is a hole with its own `center_mm` and `depth_mm`. Before, they were one hole, and its depth could include the gap. **Order:** the lowest bore of each axis has the place in the list that it had before; the other bores follow at the end. In a drawing, bores that are one circle get one set of dimensions and one center mark; the others are in `skipped[]` as `hole_<k>`. The schema is unchanged; saved values are not rewritten.
- F38 (additive, 1.53, D-091): feature types `revolve` and `groove` (`axis`, `angle_deg`, `reversed`; `upstream` = profile sketch, then the feature before it). `datum_plane` has `plane`, `offset_mm`, `on` and `tilt` when present, and its base datum plane in `upstream`. A sketch has `on` when it stands on a face by a rule and `angles_deg` when it has named angles. A pad or pocket up to a face has `up_to` and no `length_mm`.
- F38 session 2 (additive, 1.54, D-092): feature types `linear_pattern` (`features`, `axis`, `spacing_mm`, `count`, `reversed`, and with `_2` for a second direction), `polar_pattern` (`features`, `axis` | `axis_of`, `angle_deg`, `count`, `reversed`), `mirror` (`features`, `plane`), `boss` (as a pad, with `height_mm`), `hole` (`form`: `plain` | `counterbore` | `countersink` | `other`; `through_all`, `diameter_mm` or, with a thread, `drill_mm`; `depth_mm`, `counterbore_diameter_mm`, `counterbore_depth_mm`, `countersink_diameter_mm`, `countersink_angle_deg`, `thread {size, depth_mm?}`, `reversed`). `upstream` of a pattern: what it repeats, then its axis or plane. `body.holes` keeps its shape and order.
- F38 session 3 (additive, 1.57, D-095): feature type `shell` (`thickness_mm`, `direction`, `open_faces`, or `form: other` when the studio did not make it so); `upstream` is the feature before it.
- F22 (additive, D-033): `provenance` = `{"feature_history": "full" | "none", "imported": bool, "source_format", "source_sha256"}` on every live inspection. A document with `feature_history: none` has `features: []`, `body.id == "ImportedShape"` and `recognized` = `{status, method: "geometry_v0", features[], unrecognized {face_count, by_surface, reasons[]}, faces_total, note}`. Each recognized item has `type` (`hole` or `extrusion`), `origin: "recognized_not_original"`, `confidence` (`high` | `low`), numeric `fit_residual_mm` (`high` only at or below 0.01) and `notes`; holes add `diameter_mm center_mm axis depth_mm axis_aligned`, extrusions `axis length_mm profile_loops axis_ambiguous`. The stored inspection view (`GET .../inspect`) returns `provenance` from the revision's report, or `{"feature_history": "unknown"}` when none was stored.
- Legacy `DocumentManager.inspect_document` (document action) keeps its older shape until F07.
- F23 (additive, D-034): `inspect_assembly` returns `{assembly: {id, component_count, joint_count}, components[], joints[], solver: {code, ok}, degrees_of_freedom, validation}` (a `simulated: true` flag on the mock). `components[]`: `{id, source_document, source_sha256, source_changed, grounded, placement_stated, position_mm [x,y,z], rotation_deg [x,y,z], has_solid, volume_mm3, solid_count, bounding_box_mm {min,max,size} | null}`. `joints[]`: `{id, type, component_a, component_b, selectors {a,b}, gap_mm, axis_dot, satisfied}`. `degrees_of_freedom`: `{method: "computed", total, raw, status: fully_constrained | under_constrained | over_constrained, floating[], redundant_rows, per_joint[], assumption}`; **`method` is always `computed`** (FreeCAD reports none), computed by the app from the joint types assuming independent joints. Warnings: `SOURCE_CHANGED`, `COMPONENT_HAS_NO_SOLID`, `COMPONENT_UNCONSTRAINED`. `check_interference` returns `{geometric_check: true, note, interference_found, pairs[] {a, b, common_volume_mm3, bbox_overlap_mm}, checked_pairs, clear_pairs, skipped_pairs[], not_checked[], tolerance {volume_relative, volume_floor_mm3}, exact}`; the note reads "Geometric overlap of the placed solids only. Not a clearance, fit, tolerance stack or motion check."

F24 (additive, D-035): `create_drawing` returns `{drawing: {sheet, standard, scale, source_document, source_sha256}}` (the adapter adds `scale_resolved_from: "auto"` when it resolved `auto`); `add_view` returns `{view: {id, direction, edge_count, bounds}}`; `add_dimension` returns `{dimension: {id, view, kind, value_mm, source}}` with `source` `measured` (length, diameter) or `derived` (position). `export_drawing` returns `report`: `{geometry_only: true, scale, sheet, standard, views[] {id, direction, edge_count}, dimensions[] {id, view, kind, value_mm, source, text}, skipped[] {id, reason}}`; a skipped item is a hole that has no measured center or diameter, whose axis is not Z, that is beyond the drawing's hole limit (16, or 32 since D-059), or any item no requested view shows. A mock result carries `simulated: true` and `file: null`. Sheets `A4 A3 A2 A1 A0` landscape, standards `ISO ASME`, view directions `front top right isometric`, dimension kinds `length diameter position`. Hole numbers are the order of `inspect_document` `body.holes`.

F33 stage d (additive, D-048 addendum 4): `ViewModel.center_marks` (default `[]`): `{center, radius_mm, hole_index}` in view units, only on an orthographic view. `title_block` gains `document_type`; a stored block without it still loads and renders. The export report gains `titleblock_unfilled` when there is a generated title block.

F33 stage e (additive, D-050): `body.holes[].visible_from` (`inspect_document`, `inspect_shape`), for example `["+z", "-z"]`: the sides from which the hole is seen as a full circle, measured on the solid. Only for holes along X, Y or Z and only the first 32 (16 before D-059); without the key nothing is known and nothing is treated as hidden. In the export report, `skipped[]` also lists a hole that the view along its axis cannot show, with the reason and what to add. Warning `DRAWING_OMITS_HOLES` names every hole without dimensions and its reason, for each cause of a skip.

F33 projection (additive, D-057): drawing data has `projection_stated` (bool, default `false`): the document records its projection. Without it `projection` is only the F24 value `third_angle`, the sheet prints nothing and the arrangement is not checked. With it a sheet without a title block prints `FIRST ANGLE PROJECTION` or `THIRD ANGLE PROJECTION`. Its DXF has the warning `DXF_OMITS_PROJECTION` and `report.dxf_projection: false`.

F33 grouped callouts (additive, D-056):
- `add_dimension` takes `hole_indexes` (1 to 32 different indexes, D-059) instead of `hole_index`, for the kinds `diameter` and `position`. Every hole is measured. `INVALID_OPERATION` with `details.reason` `holes_differ` (more than 0.01 mm from the first one in diameter or depth, or in the coordinate of a position), `same_circle` or `hole_not_visible`, and `details.hole_index`. The result's `dimension` then has `hole_indexes` and the measured `count`. A caller cannot give a count.
- Drawing data and the report's `dimensions[]` have the same two optional fields, always together. The text of such a diameter is `4× Ø8` (ISO) or `4X Ø8` (ASME), `Ø8` for one hole: at most 2 decimals, no trailing zeros. A drawing with `hole_indexes` is **grouped**: it is planned, laid out and checked with the grouped plan. Any other drawing keeps the F24 plan and its files do not change.
- `body.holes_truncated` (`inspect_document`, `inspect_shape`, `source_model` of `export_drawing`): `{field: "visible_from", measured, total}` when not every hole's `visible_from` was measured; absent otherwise. The hole list itself is always complete.
- A DXF has the count: `4\U+00D7 %%c8` for `4× Ø8` (codes, because TechDraw writes UTF-8 under an `ANSI_1252` header).
- `skipped[]` may hold `hole_group_<n>`: a group with holes beyond the drawing's `hole_limit` has no callout.

F33 hole limit (additive, D-059): `hole_limit` (1 to 32) in the DrawingSpec, in `create_drawing` and in the drawing data: how many holes the drawing dimensions. New drawings have 32, set by the server; a request with it is refused. **Without it the limit is 16**, and the drawing is planned, checked and exported with 16. A layout edit and a rollback keep it. A spec with 16 leaves it out of `spec_hash`. `visible_from` is measured for the first 32 holes (`source_model` of `export_drawing`: the first `hole_limit`), and `holes_truncated` says when that was not all.

F33 layout rules (additive, D-060): `layout_rules` (1, 2 or 3) in the DrawingSpec, in `create_drawing` and in the drawing data: how the app draws the sheet. New drawings have 3, set by the server; a request with it is refused. **Without it the rules are 1**, the look before D-060; a layout edit and a rollback keep it, and a spec with 1 leaves it out of `spec_hash`. With 2 or more a hole callout stands outside its view with a leader to the first hole of `hole_indexes`, and `dimension_labels_clear` (`warn`) also lists a dimension text that meets an edge or a hole of a view, as `[dim_<id>, view_<id>]`. With 3 (D-061) the DXF has every size, depth, callout and note where the SVG has it; a DXF export then also has `dimension_labels_clear` and `dxf_text_places` (`warn`; `measured` lists the layers `dim_<id>` and `note_<number>` whose text or dimension line is elsewhere).

F33 (additive, ADR D-046): drawing data v2. `ViewModel` gains `kind` (`orthographic | isometric | section | detail`, default `orthographic`), `label` (default `null`), `hidden_edges` (default `[]`). `DrawingModel` gains `projection` (default `third_angle`, the F24 fact), `title_block`, `notes` and `spec_hash` (defaults `{}`, `[]`, `null`). Every new field is optional on read; F24-era data loads unchanged. Unknown keys stay refused.
D-046 amendment: `ViewDirection` gains `left` (model and C22 `views[].direction`). The C13 runtime schema keeps the F24 values until the runtime maps `left` (Step 3 acceptance). Older readers reject `left`. Since F33 stage d the runtime maps `left` and the C13 schema accepts it.

## C16 Bridge protocol (F19)

The local CAD bridge connects **outbound** to `WS /api/v1/bridge/connect`. Frames are JSON text, `{"v": 1, "type": ..., ...}`, at most 1 MiB (4 KiB before authentication), parsed against a per-direction allowlist by `common/bridge_protocol.py` (one module shared by both sides). Anything else is rejected, audited (`auth_events`, type truncated to 40 characters, reason, no content) and three rejections close the session (1008).

- **Bridge -> server:** `hello` (first frame within 5 s: `device_secret`, `bridge_version`, `protocol_versions`, `adapter_id`, `cad_version`, `operations`), `result` (`id`, C1 envelope), `file_begin` (`id`, `name`, `size`, `sha256`), `file_chunk` (`id`, `seq`, base64 of at most 256 KiB), `file_end`, `heartbeat`, `bye`.
- **Server -> bridge:** `welcome` (`session_id`, `grant_key`, `heartbeat_seconds`, `max_frame_bytes`, `max_file_bytes`, `server_time`), `command` (`id`, `grant`, `command`, `body`), `cancel` (`id`), `revoked` (close code 4401), `error` (`code`, `message`).
- **Commands** (only these; each is one typed C7 method on the bridge): `connect health_check get_capabilities inspect_document execute_operation validate_document export_document`. Bodies are the C7 request models (`DocumentRef`, `OperationRequest`, `ExportRequest`). Document names are bare names (`^[A-Za-z0-9_-]{1,80}$`).
- **Grant:** `{session_id, user_id, project_id, command, documents[], nonce, exp, mac}`; `mac` = HMAC-SHA256 (hex) with the session's `grant_key` over the other fields as sorted compact JSON. Valid 120 s (30 s skew), nonce single use, `documents` must equal the documents named by the body.
- **Files:** an `export_document` result with `data.file_transferred=true` is preceded by `file_begin`/`file_chunk`/`file_end` with the command id; the server verifies size and sha256 and substitutes `data.file` (a path in its own cache). A remote result can never set `data.file`.
- **Errors:** offline or disconnected bridge `SESSION_UNAVAILABLE` (retryable); another user's device `NOT_FOUND` (named) or `PERMISSION_DENIED` (direct call); bad or missing credentials `AUTHENTICATION_REQUIRED` (close 1008); protocol mismatch `CAD_VERSION_UNSUPPORTED`; bad file `EXPORT_FAILED`; unanswered command `EXECUTION_TIMEOUT`; too many commands in flight (4) or sockets `RATE_LIMITED`.
- **Credentials:** pairing code (10 min, single use), device secret (30 days, reusable for reconnects, revocable), session grant key, per-command grant. Routes (C11): `POST /bridge/pairings`, `POST /bridge/pair` (public, rate limited), `GET /bridge/devices`, `DELETE /bridge/devices/{id}`, `GET /bridge/sessions`; `GET /adapters` lists `bridge` with `available`. Adapter id `bridge` or `bridge:<device id>`.

## C17 Desktop channel allowlist (F20)

The PySide6 desktop shell hosts the built web app from a loopback gateway (`http://127.0.0.1:<port>`, default 47800) and exposes **one** `QWebChannel` object, `desktop`, to that origin only. Implementation: `apps/desktop/channel.py` (`ChannelPolicy`, pure Python) and `apps/desktop/window.py` (`DesktopChannel`, three slots). Answers are C1 envelopes serialized as JSON text.

| Call | Arguments | Success `data` | Rules |
|---|---|---|---|
| `openFileDialog` | `kind`: `fcstd` \| `step` \| `any` | `{name, size, data_base64}` or `null` (cancelled) | the user picks the file in a native dialog; refused above 50 MiB (`INVALID_PARAMETERS`, `details.reason=file_too_large`); the page never receives a path |
| `revealInFolder` | `artifact_path`: absolute path, at most 1024 characters | `{revealed: bool}` | the resolved path (links followed) must lie inside the shell's downloads folder or the configured workspace, otherwise `PERMISSION_DENIED` |
| `bridgeStatus` | none | `{state: offline\|connecting\|online\|unknown, adapter_id, cad_version, device, checked_at}` | read from the local bridge's loopback status port (C16 notes); an unreachable port is `offline`, a refused token or unreadable answer `unknown` |

- Any other name, and any call whose page origin is not the gateway origin, answers `PERMISSION_DENIED` with `details.reason` `call_not_allowed` or `origin_not_allowed`. Bad or extra arguments answer `INVALID_PARAMETERS` (`details.reason=bad_arguments`). Arguments are strict Pydantic models with `extra="forbid"`.
- The signal `bridgeStatusChanged(str)` carries the same status JSON.
- The shell sends natively chosen files to the page as the DOM event `desktop:file-chosen` (`detail` = the `openFileDialog` data, cancelable; the page calls `preventDefault()` when it took the file).
- The view loads only the gateway origin; other `http(s)` links open in the system browser; `file:`, `javascript:`, `data:` and other schemes are refused. The gateway forwards `/api/**` (HTTP and WebSocket) to the configured server and answers an unreachable server with a C11 envelope, HTTP 502, `SESSION_UNAVAILABLE`.
- Qt's own `deleteLater` is reachable on the exposed object (QWebChannel adds it); it can only delete the channel object.

## C18 Impact report and change requests (F21)

A **change request** changes one length parameter of one feature of an existing document, or 1 to 20 of them as one change (1.35, ADR D-072). The system measures the change on a staged copy of the head revision (a **dry run**), stores an **impact report**, and applies the change only after a human approves that exact report. Implementation: `engineering/change_intelligence/` (pure), `backend/app/services/changes.py`, `backend/app/api/v1/changes.py`.

**Impact report** (`report_version: 2`, 1 before 1.35; lengths mm, volumes mm3; JSON of `ImpactReport`, extra keys are refused):

| Key | Meaning |
|---|---|
| `report_version`, `change_request_id` (`chg_`), `document`, `base_revision_id` | what was measured, and against which revision |
| `change` | `{feature_id, parameter, old_mm, new_mm}`; `old_mm` is `null` when unknown. The first of `changes` |
| `changes[]` | every change, in the order they are applied (version 2; a report without it has only `change`) |
| `outcome` | `ok`, `failed` or `unchanged` (1.37: nothing was run, the report compares the present part with itself, it cannot be approved); a failed report has `error` (`{code, message, ...}` with a C2 code) and can never be approved |
| `affected_features[]` | `{id, type, relation: edited\|downstream, state_before, state_after, changed, flags[]}`. Flags: `failed`, `state_changed`, `missing_after`, `not_evaluated` (no result to compare) |
| `geometry` | `{bounding_box_mm: {before, after, changed}, volume_mm3: {before, after, delta}, holes[]: {before, after, flags[]}}`; hole flags `resized`, `moved`, `lost`, `new`; `null` when the dry run failed before a result |
| `validation` | C14 report of the result (`{status, checks[]}`) or `null` |
| `warnings[]` | `{code, message}`. `HOLE_LOST`: a hole of the base document is no longer in the result (a warning, not a failure). `HOLE_END_CHANGED` (1.36, D-073): after a change of thickness the holes of a cut go through the part and did not before, or the other way round; measured on the solid; the message says "The cut ..." when the profile is not made of round holes only. `SKETCH_PLANE_NOT_FOLLOWING`: a sketch at a fixed height, or on a datum plane with a fixed offset (1.53), that does not move with the change; never for a sketch with a face rule; the final report of the request repeats every warning in words in `change.warning_lines` and the result card shows them (1.53, D-091); not given for a cut that follows the top face. `NOTHING_TO_CHANGE` (1.37, D-074): the answer for the user when the outcome is `unchanged` |
| `downstream[]` | always one item for each of `features`, `assemblies`, `drawings`, `exports`, `references_in_other_documents`: `{kind, status: analyzed\|not_analyzed, reason, items[]}`. A kind that has no analyzer, or whose analyzer raised, is `not_analyzed` with a reason; it is never an empty `analyzed` |
| `report_hash` | `sha256:` + hex of the canonical JSON of the report without `report_hash` itself |

The report states measurements only. It never says a design is safe, compliant or manufacturable (C14 rule).

**Status machine** (`change_requests.status`): `draft -> analyzed | failed | unchanged`; `analyzed -> approved | rejected | stale | analyzed` (re-analysis); `approved -> applied | stale | failed`; `stale -> analyzed | rejected`. `applied`, `rejected`, `failed`, `unchanged` are final. Any other move is `INVALID_OPERATION`.

**Routes** (prefix `/api/v1/projects/{pid}`, C11 envelope, all authenticated):

| Route | Action | Notes |
|---|---|---|
| `POST /changes` | `change.create` (engineer and above) | body `{document, feature_id, parameter, new_value}` (`new_value` a length quantity), or `{document, changes: [{feature_id, parameter, new_value}]}` with 1 to 20 items, not both. The same parameter twice: `INVALID_PARAMETERS`; runs the dry run inside the request (each CAD call capped at 30 s); `Idempotency-Key`; 201, or 200 when the key was seen |
| `GET /changes`, `GET /changes/{id}` | `change.read` (viewer and above) | the view holds the status, ids, `decided_by`, `decided_at`, `error`, latest `report`, `report_hash`, `approvable`, and `result_revision` once applied |
| `POST /changes/{id}/approve` | `change.decide` (reviewer and above) | body `{report_hash}`. Missing or different hash: `APPROVAL_REQUIRED`. Head moved since analysis: `CONFLICT`, status `stale`. Re-runs the change on a fresh stage; the new result must equal the reviewed report (`reports_agree`, tolerances C3) else `CONFLICT` and nothing is saved. Validates (C14), then promotes a new revision |
| `POST /changes/{id}/reject` | `change.decide` | body `{reason}` optional |

**Several changes** run one after the other on the same staged copy, each on the result of the one before. The first failure fails the request: `error.message` names the change, `error.details.failed_change` is its number (from 1), nothing is saved. A change that is valid only together with a later one can therefore fail. One report, one hash, one approval, one revision; approval runs all of them again.

**Nothing to change (1.37, D-074):** before anything runs, `create` compares every requested value with the present one (C3 tolerance). When all are there and every `requested_` check passes on the present solid, the request ends as `unchanged` (201, no CAD operation, nothing to approve, no revision). A value the solid does not show (`unmeasured`), or shows differently, runs as before. The check is in the change service; the operation `modify_parameter` does not know it.

**Measured against the request (1.35):** the validation of every dry run that gives a result holds one check `requested_<feature_id>_<parameter>` per change (C14 shape; `expected` the new value, `measured` the outer size of the solid, or the diameters of its holes). A `fail` makes the report `failed` with `GEOMETRY_VALIDATION_FAILED` and `details.failed_checks`. `unmeasured`: the solid does not show this value directly; the status is then `warn`.

Failed dry runs cannot be approved (`INVALID_OPERATION`). A document without an inspection that lists the named parameter is `INVALID_PARAMETERS` with the candidates in `details`. Documents that do not exist: `DOCUMENT_NOT_FOUND`. An adapter that cannot import a document: `CAPABILITY_UNSUPPORTED`. A CAD call over the cap: retryable `EXECUTION_TIMEOUT`.

**Revisions:** a revision created by an applied change has `kind: promote` and `cad_revisions.change_request_id` set (revision views carry `change_request_id`, `null` otherwise). The base revision is never modified. Audit kinds: `change.created`, `change.approved`, `change.rejected`, `change.applied`, `change.failed`.

**Identifiers:** `chg_` change request; `imp_` impact report row (`IdPrefix.IMPACT`; C4's prefix list is unchanged).

**Agent:** the `modify_parameter` intent builds a plan whose dict has the `ExecutionPlan` shape plus `change: {change_id, report_hash, report}` and risk `modify`; approval is always required and auto-run never skips it (C12). `edit` on such a plan takes `new_value`, or for several changes `new_value_1`, `new_value_2` ... in the order of `changes[]`; clarification questions about one of several dimensions use the same names, and `parameter_name_<n>`. The final report (C14 side) gains `change: {change_id, status, document, change, changes, affected_features, volume_delta_mm3, warnings, not_analyzed}`.

**How to add a downstream analyzer** (F23 assemblies, F24 drawings): see `engineering/change_intelligence/analyzers.py`; `register(kind, analyzer)` with `analyzer(ctx) -> DownstreamItem`. No other file changes.

## C19 Drawing intake (F25, ADR D-036)

A drawing (PDF, PNG or JPEG) is untrusted data: it is read by code into a `DrawingInterpretation` and never reaches a prompt.

```json
{"source_name": "plate.pdf", "source_sha256": "...", "pages": 1, "unit": "mm | in | null",
 "items": [{"id": "it_1", "kind": "length | diameter | radius | scale | unit_note", "raw_text": "4x Ø8",
            "value_mm": 8.0, "count": 4, "page": 1, "x": 0.2, "y": 0.1, "w": 0.05, "h": 0.02,
            "confidence": 0.99, "source": "pdf_text | ocr", "status": "ok | uncertain | conflict | rejected",
            "reasons": ["role_guess"], "candidates": [{"kind": "diameter", "value_mm": 6.0}],
            "field": "hole_diameter | null", "critical": true, "confirmed": false}],
 "ignored_text_count": 0, "notes": [], "engine": {"text": "pypdf", "kind": "pdf"}}
```

- `x y w h` are fractions of the page, `y` from the top. `value_mm` is null when no trustworthy value exists (merged labels, unknown unit). Reasons: `low_confidence` (OCR below 0.85), `diameter_symbol_suspected`, `merged_labels`, `stray_glyph`, `unit_unknown`, `role_guess`, `role_proposed`, `duplicate_role`, `user_corrected`.
- **Pending** (blocks building): a dimension item that is not `ok` or is `critical`, until `confirmed` (rejected items never block). Roles `plate_length plate_width plate_thickness hole_diameter` are always `critical`.
- **Decision** `{item_id, action: accept | correct | reject, value_mm?, field?, kind?}`; `accept` needs a value and no conflict; `correct` needs `value_mm > 0`. A person may also state the sheet `unit` (`mm | in`) once when `unit` is null; it confirms nothing and cannot override a stated unit. A decision that cannot hold is refused with a `notice`; the gate stays closed.
- **Requirements:** only confirmed `ok` items with a role become requirements: `provenance: "extracted"`, `source: "attachment:<name>"`, `span` = the sheet text, `confirmed: true`; `4x Ø8` also gives `hole_count`.
- **C6 gate:** an `extracted` requirement with `confirmed: false` never reaches a plan: `build_cad_ir` raises `CLARIFICATION_REQUIRED` with `details.unconfirmed` (also for text extracted from any attachment). `user` provenance counts as confirmed.
- **C9:** the run pauses in `confirm_drawing` (status stays `needs_clarification`), after `classified` and before requirement extraction; plan approval is still required afterwards (C12).
- **C10:** the job status is `needs_clarification`; the progress event has `payload.phase = "drawing_confirmation_required"` and `items`.
- **C11:** `POST /projects/{id}/drawings?filename=` (raw body, up to 20 MiB, 201), `GET /projects/{id}/drawings/{drawing_id}`, `GET .../drawings/{drawing_id}/source` (the original, inline), `drawing_id` on `POST /requests` and `POST /jobs` (`NOT_FOUND` unless it belongs to the project), `POST /requests/{id}/drawing-confirmations` `{confirmations: [...] | null, unit?}` (202; `null` cancels; 409 when nothing is pending). The request view gains `awaiting: "drawing_confirmation"` and `drawing_confirmation: {source, items, pending, notes, notice}`; `POST .../clarifications` with answers is 409 while a drawing confirmation is pending. Drawing ids use the `art_` prefix (C4 unchanged). Unreadable files are `INVALID_PARAMETERS` (reason in the message: empty, unsupported type, too large, no text, unreadable); a missing optional package is `CAPABILITY_UNSUPPORTED`.
- **Upload as a job (F34, D-083):** `POST .../drawings?wait=false` answers 202 `{drawing_id, job_id, status: "reading", events_url, stream_url}`; job kind `drawing_intake`, stages `read` and `save`, `completed` carries `{drawing_id, value_count, pending_count, unit}`. `Idempotency-Key` counts only here; a replay is 200 with `Idempotent-Replay: true`. A failed, cancelled or timed-out reading leaves no drawing. Without `wait=false` the 201 answer is unchanged.
- **List and delete (F34):** `GET .../drawings` → `{items: [{id, project_id, status: reading | ready | failed, name, kind, size_bytes, uploaded_at, uploaded_by, job_id, retain_until, unit, value_count, source_url}], next_cursor, retention_days}`. `DELETE .../drawings/{drawing_id}` → 204; `CONFLICT` while it is read or a request waits for its values. `retain_until` is stored, not enforced (F55).
- **Request view (F34):** `drawing_id`, and `drawing_deleted: true` when the original is gone. `drawing_confirmation` has `places_shown`.
- **Places (F34):** `x y w h` refer to the page as a viewer shows it (after rotation, crop box and straightening). `places_shown: false` means that they cannot be marked; a stored interpretation without the field counts as true.
- **One role, one value (F34):** two confirmed values, or hole counts, that differ for one role are refused: `INVALID_PARAMETERS`, `details: {reason: "duplicate_role", field, item_ids}`. Equal ones are allowed.
- **Gateway:** `Message.images` (PNG or JPEG bytes); providers that cannot read images raise `CAPABILITY_UNSUPPORTED` (`details.reason = images_unsupported`).

## C20 Knowledge and rule packs (F26, ADR D-037)

Uploaded documents are untrusted data. Retrieved passages are **display data**: they never reach a requirement value or a parse, and only the node `answer_question`, with a model on this computer (`is_local`; F35, D-084): its first prompt has the passages, its second (1.47, D-085) only the sentences of the answer and the question.

```json
{"document": {"id": "art_...", "project_id": "proj_...", "name": "guide.pdf", "kind": "pdf | docx | markdown | text", "size_bytes": 1234, "sha256": "...",
              "chunk_count": 12, "embedder_id": "ollama:nomic-embed-text", "status": "active", "created_by": "usr_...", "created_at": "..."},
 "chunk": {"chunk_id": "16 hex", "ordinal": 0, "text": "...", "page": 2, "heading_path": ["Hole placement"]},
 "hit": {"text": "...", "score": 0.74, "citation": {"document_id": "art_...", "document_name": "guide.pdf", "document_sha256": "...",
         "chunk_id": "...", "page": 2, "heading_path": ["..."], "quote": "first 300 characters"}},
 "search_answer": {"query": "...", "hits": [], "note": "The closest passages in your uploaded documents, ranked by similarity. They may not be the most relevant ones, and they are reference text, not verified requirements."}}
```

- **Limits:** 20 MiB per file, 200 documents per project, 500 chunks per document, query 1 to 500 characters, `k` 1 to 20. Refusals are `INVALID_PARAMETERS` with `details.reason`: `empty`, `too_large`, `unsupported_type`, `type_mismatch`, `parse_failed`, `archive_unsafe`, `no_text`.
- **Chunks:** target 800, max 1200 characters, overlap 100; `chunk_id = sha256(document_sha256 + ordinal)[:16]`.
- **Routes** (prefix `/api/v1/projects/{project_id}`): `POST /knowledge?filename=` (raw body, 201; `Idempotency-Key` supported; a duplicate sha256 is `CONFLICT`), `GET /knowledge`, `POST /knowledge/search` `{query, k}`, `GET /knowledge/{document_id}`, `GET /knowledge/{document_id}/chunks`, `DELETE /knowledge/{document_id}`, `POST /rule-packs` (raw YAML, 201), `GET /rule-packs?active_only=`, `POST /rule-packs/{rule_pack_id}/deactivate`.
- **Upload as a job (F35):** `POST /knowledge?wait=false` answers 202 `{document_id, job_id, status: "indexing", events_url, stream_url}`; stages `read`, `index`, `save`; `completed` carries `{document_id, chunk_count}`. Type, size, duplicate and limit are refused at once. A failed or cancelled job keeps nothing. `GET /knowledge` has `indexing: [{document_id, job_id, name}]`, the uploads whose job has not ended.
- **Answer (F35),** in the request view, else `null`: `answer {outcome, sentences[{text, citations[passage id]}], passages[{id, document_id, document_name, chunk_id, page, heading_path, text | null, deleted}], note | null}`. `outcome`: `answered`, `passages_only` (the answer failed the check), `not_found`, `cloud_model` (the project's model is not local, so nothing was sent), `no_documents`. `not_found` is also the outcome when the second look says that the sentences do not give what was asked, `passages_only` when that look is unusable. Before it, code answers `not_found` when the question asks for a number ("how many", "in millimetres") and no sentence states one (1.48, D-086). A sentence that repeats an earlier one is left out and its citations are added to the first. Only `answered` has sentences; each cites at least one passage of the list, and its numbers stand there. `text` is `null` and `deleted` is true when the document is gone. The answer is also one message of the conversation (role `assistant`), without passage text.
- **Refused questions (F35):** `INVALID_PARAMETERS` for more than 500 characters or an attached drawing; `PERMISSION_DENIED` for an assistant token, whose request views always have `answer: null`.
- **Actions:** `KNOWLEDGE_READ` (viewer and above), `KNOWLEDGE_WRITE` (engineer and above). Another project's id is `NOT_FOUND`.
- **Clarification hints (C9 question, additive):** each question may carry `hints: [{quote, score, citation}]` and `hints_note`. `score` is a similarity, not a confidence. A source failure gives `hints: []` and a note.
- **Rule pack format:** YAML, at most 64 KiB, 1 to 100 rules. `pack: {id, version, title, owner_note}`, `rules: [{id, title, check, params, severity: fail | warn, applies_to: {intent}, citation: {document, locator}}]`. Closed checks: `min_hole_edge_distance`, `min_hole_spacing`, `hole_diameter_range`, `thickness_range`, `bbox_max`, `hole_count_max`. A limit is `{value, unit}` or `{factor_of_hole_diameter}`. Aliases and duplicate keys are refused on purpose. See `docs/rule_packs.md`.
- **Pack lifecycle:** a new version must exceed the latest (`CONFLICT`, `reason=version_not_newer`); files are stored with sha256; a mismatch is never evaluated (`INTERNAL_ERROR`, `reason=integrity`).
- **C14 additive:** rule checks have ids `rule_<pack>_<rule>` (`_<k>` per hole, 1-based) and the extra keys `rule_id pack_id pack_version configured citation severity`; `expected` may be `{min, max}`. The report source `rule_packs` lists the packs used. Results are labeled "configured checks, not compliance". An unmeasurable check is `unmeasured` (overall `warn`). `min_hole_spacing` leaves out pairs on one axis; `hole_count_max` counts every bore (1.52, D-089).
- **C2 usage:** `INVALID_PARAMETERS` reasons above; `CAPABILITY_UNSUPPORTED` with `details.reason = knowledge_packages_missing`; `LLM_UNAVAILABLE` (retryable) when the embedder is unreachable; `LLM_OUTPUT_INVALID` for a malformed embedding answer.
- **Audit:** kinds `knowledge.added|removed|searched|hinted`, `rules.added|deactivated`, holding counts and ids only, never passage text.

## C21 Workflows and batches (F27, ADR D-038)

A workflow is data. It never contains code, and an imported file is untrusted.

```json
{"schema_version": "1", "name": "Mounting plate", "description": "plain text, 500 chars",
 "parameters": [{"id": "width", "label": "Width", "kind": "length", "unit": "mm", "default": null, "min": 10, "max": 1000}],
 "steps": [{"id": "s1", "operation": "create_sketch", "params": {"plane": "XY", "geometry": [{"type": "rectangle", "width": {"param": "width", "unit": "mm"}}]}}],
 "expectations": [{"id": "e1", "type": "bbox_x", "expected": {"param": "width"}, "unit": "mm", "tolerance": 0.01}],
 "source": {"request_id": null, "plan_hash": null}}
```

- **Operations:** exactly `create_box create_cylinder create_sphere create_cone create_sketch add_pad add_pocket add_hole create_fillet create_chamfer`. Anything else is `UNKNOWN_OPERATION` with `details.path`.
- **Substitution:** a number inside a step or an expectation is a literal or a reference: `{"param": id}`, `{"param": id, "scale": n}` or `{"terms": [{"param": id, "scale": n}, ...], "offset": n}` (1 to 4 terms). A reference is replaced by `sum(scale * value) + offset`; that linear sum is the only computation, and the result is rounded to 9 decimals. A reference stands where a number is, so a quantity keeps its unit (`{"value": {"param": id}, "unit": "mm"}`). The step `id` becomes the plan step's feature id; `sketch_id` of `add_pad`/`add_pocket` must match an earlier `create_sketch`. Step ids, parameter ids and expectation ids are unique. Every referenced id is declared, every declared parameter is used, `min <= default <= max` (count parameters are whole numbers). A parameter with no default and no value is `MISSING_REQUIRED_PARAMETER` (`details.parameters`). The executor schemas are checked on instantiate, and on write when every parameter has a default.
- **Limits:** 60 steps, 40 parameters, 256 KiB, names 80 and descriptions 500 printable characters, duplicate JSON keys refused. `content_hash` = SHA-256 of canonical JSON; an imported hash must match (`INVALID_PARAMETERS`, `reason=hash_mismatch`).
- **Run:** instantiate to an `ExecutionPlan` (parameter `source` is `user` or `default`, so C12 approval and assumptions apply), approval by `plan_hash`, then the F10 node functions. Job kinds `workflow_run`, `batch_run`.
- **Batch:** `{"id": "bat_...", "workflow_id", "workflow_version", "status", "stop_on_first_failure", "batch_hash", "items": [{"index", "values", "plan_hash", "status", "revision_id", "validation_status", "error", "started_at", "finished_at"}]}`. Batch status: `awaiting_confirmation running completed completed_with_errors failed cancelled`. Item status: `queued running completed failed cancelled skipped`. At most 200 items. Confirm body `{"batch_hash", "confirm_item_count"}`; wrong hash `APPROVAL_REQUIRED`, wrong count `INVALID_PARAMETERS`.
- **Risk (C12):** a batch is `high`; confirmation needs `batch.confirm` (reviewer and above). A single run follows the plan's own risk.
- **Events (C10):** batch progress is `progress {phase: "batch_item", index, total, status}`. `run_at` is UTC, at most 30 days ahead, one-shot.
- **Actions:** `workflow.read` (viewer+), `workflow.write`, `workflow.run` (engineer+), `batch.confirm` (reviewer+).
- **Routes** (prefix `/api/v1/projects/{project_id}`): `POST/GET /workflows`, `GET/PUT/DELETE /workflows/{id}` (`PUT` needs `If-Match: <content_hash>`), `POST /workflows/{id}/dry-run|runs|export|import|macro`, `POST/GET /batches`, `GET /batches/{id}`, `POST /batches/{id}/confirm|cancel`. Exact shapes: `docs/openapi.json`.
- **Macro:** deterministic text download built from a closed template table; never stored for execution and never run by the app.

F33 (D-047): drawing data v3. `ViewModel` gains optional `cut_line`, `detail_circle`, `hatch` and `expected_cut_area_mm2` (all default `null` or `[]`). `DimensionModel.kind` gains `depth` (needs an axis; only on a `section` view). Every new field is optional on read. Addendum 1: `ViewModel` also gains `base_view` (the orthographic view that carries the cut line; it and `cut_line` come together, only on kind `section`) and `cut_material_points` (points in the section view's units); `cut_line` is `{p1, p2, label, arrows}` with `arrows` the viewing direction as a unit vector. `detail_circle` (stage c) is `{center, radius_mm, label, ratio}` or `null`, on an orthographic view only: `center` in that view's units (part mm, Y up, origin at the view's center), `ratio` 2, 5 or 10 relative to the real part. It names exactly one `detail` view by its `label`. A detail view's own units have the origin at the detail's center, its `bounds` are the detail circle's box and its `scale` is the ratio. `report.views[]` of a detail adds `kind`, `label` and `scale`.

## C22 DrawingSpec v1 (F33, ADR D-046)

Strict request for a drawing built from a part revision. `drawing_spec_version: "1"`.

- Required: `source_document`, `source_revision_id`, `source_sha256` (64 hex), `standard` (`ISO | ASME`), `projection` (`first_angle | third_angle`, no default), `sheet` (`A4`..`A0`), `scale` (`auto` or a ratio > 0), `views`.
- `views[]`: `id`, `kind` (`orthographic | isometric | section | detail`), `show_hidden` (required bool). Orthographic and isometric need `direction` (`front | top | right | left | isometric`; `left` per the D-046 amendment, accepted by the model, refused by the C13 runtime until Step 3). Section needs `base_view`, `cut` (`{axis, feature}`) and `label`. Detail needs `base_view`, `anchor` (`feature`), `radius_mm`, `scale` (an absolute ratio relative to the real part, ISO 5455; not relative to the parent view), `label`.
- Optional, default empty: `title_block` (`dict[str, str]`, validated in Step 2e), `notes` (`list[str]`), `layout` (view id to sheet point, applied in Step 2c).
- `ASME` allows only `third_angle`. Unknown fields are refused. `spec_hash` = SHA-256 of the canonical JSON.
- `LayoutPatch` is below (D-054).

**Storage (F33 Step 4, D-051):** a drawing revision is saved with one `drawing_specs` row (`drw_` id, the whole spec, `spec_hash`, the scale drawn as `scale_text`) and one `revision_links` row (`kind` `drawing_of`, the source revision and its checksum), in one transaction: all three or none. The source must be that stored revision of the same project; a checksum that differs is `CONFLICT` (`source_checksum`). A drawing is saved only with status `pass` or `warn`; an override reason does not help. A document of type `drawing` takes no revision without its spec (`drawing_needs_spec`).

**`cad_documents.document_type`:** `part | drawing | assembly | unknown`. `unknown` is the default and means that nobody has checked: every document from before migration 0009 and every upload. Do not read it as `part`. A new document is `part` only when its report measured exactly one solid, `drawing` when it is saved with a drawing spec, else `unknown`; `assembly` is never guessed (D-051). Document views show it as `document_type`.

**Routes (F33 Step 4 part 5, D-052, D-053)**, prefix `/api/v1/projects/{project_id}/documents`. Exact shapes: `docs/openapi.json`.

- `GET /{name}/drawing-options` (`document.read`): standards, projections, sheets, scales, title fields, and proposed views, sections and details with reasons. `part.holes_dimensioned_max` (32: the limit of a new drawing, D-059) and `part.holes_truncated` (as in C15, or null) say what a sheet and the inspection leave out. Query: `revision`, `adapter_id`, `standard`, `sheet`. Measures the part.
- `POST /{name}/drawing-sheets` (`drawing.create`, engineer and above): 202 `{job_id, drawing_name, source, spec_hash}`; `Idempotency-Key` (replay 200, another body or part 409 `CONFLICT`). Body: the DrawingSpec fields without `source_*`, which the server fills in, plus `drawing_name` (default `<name>_drw`), `revision_id`, `adapter_id`, `timeout_seconds`. Refused before a job exists: `INVALID_PARAMETERS` 422, `CAPABILITY_UNSUPPORTED` 422, `DOCUMENT_NOT_FOUND` 404, `CONFLICT` 409 when the drawing name is used.
- `GET /{drawing}/sheet` (`document.read`): what was asked, what was drawn, checks. `stale` is true when the part's current revision has another checksum than the drawing's source; `stale_reason` is `source_changed`, `source_missing` or `null`.
  - View frames (D-058): `layout_frames` is `{view id: {"size_mm": [width, height], "room_mm": {left, bottom, right, top}}}` and `layout_area` is `[x0, y0, x1, y1]`, sheet mm, origin at the lower-left corner; the view's center is in `layout`. From the stored report, so also when `stale`. Both `null` for a drawing saved before contracts 1.26.
- `GET ""` (the list) and `GET /{name}` (`document.read`): `source_document` is the name of the part a drawing was made from, `null` for every other document (D-058).
- `GET /{drawing}/sheet/preview.svg` (`artifact.download`): the stored SVG after a checksum check, `Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; sandbox`, `nosniff`, `X-Preview-Sha256`.
- `PUT /{drawing}/layout` (`drawing.edit`, engineer and above): body `LayoutPatch`; 202 `{job_id, drawing_name, base_revision_id, spec_hash, placed_again, warnings}`; `warnings[]` (`{code, message}`) holds `DIMENSIONS_REGROUPED` when a drawing made before D-056 gets grouped callouts by this edit (the exception to "what is not named stays as drawn"); `Idempotency-Key` as above. Refused before a job exists: 422 `INVALID_PARAMETERS` (bounds, `view_outside_sheet`, `views_overlap`, `views_do_not_fit`), 409 `CONFLICT` (the base is not the current revision), 404.
- `POST /{drawing}/export` (`document.download`, existing route): `PDF | SVG | DXF | FCStd`. Answer: `{export_id, document, revision_id, format, sha256, size_bytes, validation {status, checks}, limits {loses, summary}, warnings [{code, message}], stale, stale_reason, download_url}`; `FCStd` has no `export_id`. Warning `DRAWING_SOURCE_CHANGED` whenever `stale`. Warning `FCSTD_PAGE_NOT_READABLE` (1.33, D-067) at every `FCStd` of a drawing: the page that FreeCAD shows is not a readable drawing, the PDF and SVG are. Warning `FCSTD_SAMPLE_TITLE_BLOCK` (1.32, D-066) at `FCStd` only, when the stored file has a sheet template of FreeCAD instead of the app's: its title block does not show the drawing's values. The file is handed out unchanged. STEP, IGES and STL of a drawing, and PDF, SVG and DXF of a part, are `EXPORT_UNSUPPORTED`. The route takes an `Idempotency-Key` for every format.
- `POST /{drawing}/revisions/{rev}/rollback` (`document.rollback`): the new revision gets a copy of the spec row, the link and the stored report of `rev`.
- Measuring a part in a request (options, layout): at most two at the same time, else `RATE_LIMITED` 429; 30 s in all, else `EXECUTION_TIMEOUT` 504.

**`LayoutPatch` (D-054)**, strict; only `base_revision_id` is required:

- `positions`: view id to `[x, y]` (sheet mm, view center) or `null` (the app places it). Never clamped.
- `scale`: a ratio of the standard list (10:1 to 1:200); `auto` is refused. The app places its own views again; a view a person placed, in this patch or an earlier one, stays, and the patch is refused with that view's name when the layout does not fit.
- `visible`: view id to `true` or `false`. At least one view stays visible.
- `title_block`: the fields to change (at most 120 characters each); an empty text clears an optional field.
- `notes`: all notes of the sheet, at most 10 of 200 characters.
- What is not named stays as drawn, with the drawn scale. Applying the patch is the person's approval (C12): it is their own edit, always a new revision, from the same part revision.

**Job (C10):** kind `drawing_build`. Progress is `progress {node, status: "running", step, steps}`, `node` one of `source layout sheet views sections details dimensions annotations title_block export save`. Result: `{document, revision_id, validation_status, spec_hash}`. A failed check ends the job `failed` with `GEOMETRY_VALIDATION_FAILED`; failed, cancelled and timed-out jobs save nothing. A layout edit is the same job kind with `base_revision_id` in its command; a base that is no longer current when the job saves is `CONFLICT`. Audit kinds: `drawing.created`, `drawing.layout_applied`, `drawing.exported`.

## C23 Live view messages (F57, ADR D-070)

Between `cad_adapters/freecad_live/client.py` and the add-on `freecad_addon/CADStudioLive`, over TCP on 127.0.0.1. `~/CADStudioLive/session.json` (mode 0600, `{v, port, token}`) is written at every start of FreeCAD with a new random port and token, and removed at exit. The add-on's home folder is `SNAP_REAL_HOME` when that is set, and `CADSTUDIO_LIVE_HOME` names another folder. The server has no default: without `CADSTUDIO_LIVE_HOME` (a full path) it never looks for a window and answers `SESSION_UNAVAILABLE` with `details.reason = live_view_off`.

One JSON object per line, at most 1 MiB. Every message has `v: 1`, `type` and exactly the fields below; anything else is refused and closes the connection. The add-on logs the code of a refusal, never the content.

| Message | Fields | Answer `data` |
|---|---|---|
| `hello` (first, within 5 s) | `token`, `runtime_sha256` | `addon_version`, `cad_version` |
| `begin_run` | `run_id` | `run_id`; opens a new document, once per id |
| `step` | `run_id`, `operation_id`, `operation`, `params`, `source` (name or null), `target` (name), `tolerances` (`linear_mm`, `volume_relative`) | `result` (what the C13 handler returned), `object_count`, `file` (`name`, `size_bytes`, `sha256`) |
| `end_run` | `run_id` | `run_id`; removes the copies of the run except the last |
| `cancel` | `run_id` | `run_id`; no further step is drawn |
| `name_tab` (1.39) | `run_id`, `revision` (id), `title` (`<document> r0001`) | `revision`; the tab of a finished run now shows this saved revision |
| `show_revision` (1.39) | `base` (revision id or null), `revision`, `title`, `changes` (0 to 20 of `feature_id`, `parameter`, `value` in mm), `tolerances`, `expected` (`size_mm`, `volume_mm3`), `file` (`name`, `size_bytes`, `sha256`) | `shown`, `reason` |

**`runtime_sha256` (1.49, D-087)** is one SHA-256 over all runtime files, not the hash of one file: for `freecad_runtime.py` and then each `cad_runtime/*.py` in the order of their names, the file name, a zero byte and the SHA-256 of the content. App: `runtime_digest()`; add-on: `load_runtime()`. When it differs, `hello` is refused with `CAD_VERSION_UNSUPPORTED`, and the app says that the add-on must be reinstalled.

Answer: `{v, ok, data, error: {code, message, details} | null, warnings}`.

- **Operations:** `create_sketch`, `add_pad`, `add_pocket`, `add_hole`, `create_fillet`, `create_chamfer`. Parameters are validated by the app before they are sent.
- **Paths:** no message carries one. A copy is `~/CADStudioLive/documents/<target>.FCStd` and never overwrites a file.
- **Repeats:** a drawn `operation_id` with the same input returns its stored answer and draws nothing; with other input it is `CONFLICT`.
- **Order:** `source` must be the `target` of the step before it (null for the first), else `INVALID_OPERATION`.
- **A failed step** is undone, ends the run and leaves the earlier steps. Later steps of the run get the same failure.
- **Showing a saved revision (D-077):** the revision is saved before the message is sent. When a tab shows `base` as the app left it, each change is one undo entry there, size and volume are compared with `expected`, and the tab takes the new title: `shown = same_tab`. Otherwise the copy that the app put into `documents` is checked (size, SHA-256) and opened: `new_tab`, with `reason` `not_open`, `being_edited`, `changed_by_hand`, `change_failed` or `result_differs`; the last two undo what was drawn. A revision that is already open and unchanged comes to the front: `already_open`. A tab changed by hand is never drawn in. While a change is shown, `begin_run` is `RATE_LIMITED`.
- **Add-on version:** `show_revision` and `name_tab` need `addon_version` 0.2.0. To an older one the app does not send them and reports `CAD_VERSION_UNSUPPORTED`; new parts are still drawn.
- **Codes:** wrong token `AUTHENTICATION_REQUIRED`; other handlers or protocol version `CAD_VERSION_UNSUPPORTED`; unknown message or operation `UNKNOWN_OPERATION`; bad fields `INVALID_PARAMETERS`; second client or run `RATE_LIMITED`; document changed by hand `CONFLICT`; document closed, unknown run or no window `SESSION_UNAVAILABLE`; no answer in time `EXECUTION_TIMEOUT`; cancelled `EXECUTION_FAILED` with `details.reason = cancelled`; a file or answer that does not match `CAD_PROCESS_FAILED`.

---

## C24 Model policy and usage of a project (F36, ADR D-079)

- **`ModelPolicy`** `{allow_external=false, provider=null, max_output_tokens=null, daily_budget_usd=null}`. `provider` is an entry of `configs/model_providers.yaml`; `null` is the server's default. No stored policy equals these defaults: local models only. A cloud model answers only when `provider` names it.
- `GET /projects/{pid}/settings/models` (`settings.read`: admin, owner): `{policy, effective{provider, model, is_local} | null, server_default, external_allowed_by_server, choices[]{name, model, is_local, configured, selectable, max_output_tokens, price | null}, spent_today_usd, updated_by, updated_at}`. `effective` is `null` when the server no longer offers the chosen entry. A key is never returned; `configured` says whether the server has one.
- `PUT` on the same path (`settings.write`: admin, owner): body `ModelPolicy`, replaces the policy, answers like `GET`. `INVALID_PARAMETERS` with `details.field` for an unknown entry, a closed server gate, `allow_external` without a named `provider`, a cloud model without `allow_external`, without a budget, or without a price and an output limit. A change writes the audit event `model_policy_changed` `{before, after}`, where the token limit is named `output_limit`.
- `GET /projects/{pid}/usage?from=&to=` (`usage.read`: reviewer, admin, owner; **not** engineer): UTC days, inclusive, default the last 30, at most 366. `{from, to, items[]{day, provider, model, is_local, calls, failed_calls, input_tokens, output_tokens, cost_usd}, total}`.
- `GET /projects/{pid}` has `model {id, is_local} | null` for every member. The request view has `model {id, provider, is_local, calls, cost_usd} | null`: the last model that was called for the request.
- **Ledger** `llm_calls`: one row per call, no prompt or answer text. `outcome` is `reserved` while the call runs, then `ok`, `crashed` or the reason of the error. A cloud call reserves its highest possible cost first.
- **Release switch** `whole_parts` (1.58, F39, D-103): a setting of an entry in `configs/model_providers.yaml`, `false` by default and for every model today. `true` lets the chat build new shapes (`create_part`, C9) with this model, only in projects whose policy names this entry in `provider`; the server's default never counts. It may be set only when the four conditions of the release gate in D-103 are met (1.59). It is not part of `ModelPolicy` and not shown in the answers of this section.

---

## C25 MCP tools (F58, ADR D-080)

`python -m mcp_server`, transport stdio, name `cad-studio`. A client of C11 with an assistant token. The tools are exactly these; none approves, edits, rejects, rolls back, deletes, imports or exports.

| Tool | Arguments | Answer |
|---|---|---|
| `list_projects` | none | `projects[]{id, name, description}` |
| `list_parts` | `project_id` | `parts[]{name, type, revision, validation_status}` |
| `inspect_part` | `project_id`, `name` | `name, revision, validation_status, size_mm, features[]{id, operation}, checks[], history` |
| `propose_part` | `project_id`, `text`, `live=false` | request state |
| `answer_questions` | `project_id`, `request_id`, `answers{field: text}` | request state |
| `get_request` | `project_id`, `request_id`, `wait_seconds=25` (0 to 60) | request state |

**Request state:** `{status, message, project_id, request_id, questions[]{field, question, choices}, plan | null, approve_url | null, result | null, error | null}`.

- `status`: `working`, `questions`, `waiting_for_approval`, `needs_person`, `completed`, `rejected`, `cancelled`, `failed`.
- `plan`: `{summary, document, steps[], dimensions[]{id, name, value, unit, source}, assumptions[], limits[]}`; `source: "default"` is an assumption. `result`: `{outcome, document, revision, size_mm, checks[]{id, expected, measured, unit, status}, limits[], disclaimer}`. Lengths are mm.
- `message` is a fixed text per status. Names, request texts and reports are only in the other fields.
- `approve_url` is `<web>/c/<conversation>?project=<project>`, set while a person must act.
- `propose_part` and `answer_questions` wait up to 25 s until the studio stops working. `get_request` waits until the status or the plan changes, and answers at once when there are questions or the request has ended.
- The same project, text and `live` while the first proposal is open uses the same `Idempotency-Key` and gives the same request back.
- Errors are MCP tool errors with the C2 code and message. The server does not start against a server in local mode or with a token that is not accepted; when the API is not running yet, every tool checks this before its first call.
- Environment: `CADSTUDIO_URL` (default `http://127.0.0.1:8000`; loopback, or `https`), `CADSTUDIO_ASSISTANT_TOKEN`, `CADSTUDIO_WEB_URL` (only when the web app has another address).
