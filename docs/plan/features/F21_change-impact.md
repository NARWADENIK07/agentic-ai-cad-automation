# F21 — Parameter change and impact analysis

| | |
|---|---|
| Phase | 5 Engineering intelligence |
| Depends on | F04, F11, F13 |
| Spec depth | detailed |
| Branch | `feature/F21-change-impact` |


## 1. Goal

Before a parameter changes, show what it affects: dependent features, measured geometry change (before and after), and downstream artifacts. Then execute the change as a reviewed, staged revision linked to its change request. Nothing is applied before a human approves the report; the source revision is never modified.

## 2. Read first

- `docs/plan/CONTRACTS.md` C14, C15 (and C2, C9, C10, C12 as used)
- `docs/plan/CODEMAP.md` (modify_parameter runtime op, revisions, change tables)
- Code: `cad_engine/runtime/freecad_runtime.py` `_op_modify_parameter` (already returns `affected_features`, `changed_features`, old/new value, geometry), `cad_engine/schemas/features.py` `ModifyParameterParams`, `storage/revisions/store.py` (`stage/promote/discard`), `backend/app/repositories/revision_store.py`, `agent_core/execution/{runner,measure,artifacts}.py`, `agent_core/planning/ir_builder.py`, `backend/app/services/documents.py`, `backend/app/database/models.py` (`ChangeRequest`, `ImpactReport`, stubs from F11)

## 3. Build

Facts found in the code: the runtime op `modify_parameter` exists and already reports affected/changed features and fails with `GEOMETRY_VALIDATION_FAILED` on broken geometry. Tables `change_requests` and `impact_reports` exist (generic repositories, no logic, no link to revisions). `modify_parameter` and `inspect_document` intents stop at `CAPABILITY_UNSUPPORTED` in `ir_builder`/`plan` (F10). F19 cannot upload an existing revision to a bridge (bridge modify stays out of scope).

1. **Package `engineering/change_intelligence/`** (pure, no CAD library, no DB):
   - `models.py`: `ImpactReport` (below), `ChangeSpec` (`document`, `feature_id`, `parameter`, `new_value` as C3 quantity), `FeatureImpact`, `MeasuredDelta`, `DownstreamItem`.
   - `graph.py`: dependency graph from the C15 inspection (`features[].upstream`) plus parameter ownership (which feature or profile sketch holds a named parameter). `affected_by(feature_id)` returns the transitive downstream set in feature order.
   - `analyzers.py`: registry `DOWNSTREAM_ANALYZERS: dict[str, Analyzer]`. Built in now: `features` (graph result). Declared but returning `not_analyzed`: `assemblies` (F23), `drawings` (F24), `exports` (existing STEP/GLB artifacts of the base revision are listed as stale if present), `references_in_other_documents`. Rule: an analyzer that is missing or cannot run is reported `not_analyzed` with a reason, never as empty.
   - `compare.py`: before/after deltas from two inspections: bounding box, volume, `body.holes` (diameter, center), per-feature state. Flags features whose state changed, features that went to `error`, and holes that moved or changed size beyond tolerance (C3 tolerances from settings).
2. **Dry run service** `ChangeImpactService` in `backend/app/services/changes.py`: stage the base revision (`store.stage`), copy the working file into the adapter workspace, run `modify_parameter` through the adapter on that copy, inspect both before and after, build the report, `store.discard` the staging. If the operation fails, the report is still produced with `outcome: "failed"` and the C2 error; the change cannot be approved.
3. **Workflow and states** (`change_requests.status`): `draft` → `analyzed` (report stored) → `approved` | `rejected` | `failed` → `applied`. Approval needs role action `change.approve` (engineer and above; viewers read only). Apply re-runs the same operation on a fresh stage of the same base revision, checks the new inspection equals the dry run within tolerance (else status `stale`, nothing promoted), validates (C14), and promotes a new revision with `operation_ids` and a link `change_request_id` on the revision. If the head moved since analysis, the request is `stale` and must be re-analyzed.
4. **Persistence**: migration 0006 adds `change_requests.base_revision_id`, `result_revision_id`, `decided_by`, `decided_at`, `error`, and `cad_revisions.change_request_id` (nullable). Models and migrations must agree (existing test). `ImpactReport.report` holds the C-level JSON below. Repos for both already exist; add a status check and `latest_for(change_id)`.
5. **API** (prefix `/api/v1/projects/{pid}`, C11 envelope, `Idempotency-Key` on POSTs): `POST /changes` (body: `document`, `feature_id`, `parameter`, `new_value`; runs the dry run as a job, 202), `GET /changes`, `GET /changes/{id}` (request + latest report), `POST /changes/{id}/approve` (carries `report_hash`; mismatch → `APPROVAL_REQUIRED`), `POST /changes/{id}/reject`. Events use the existing job events (C10) with phase `impact_analyzed`. Audit rows for create, approve, reject, apply.
6. **Agent intent**: `modify_parameter` becomes executable as an impact-first flow: `plan` for this intent is the change request (policy is always `approval_required`, never auto-run, C12). The agent resolves `document_name`, finds the feature owning `parameter_name` from inspection (ambiguous or missing → clarification question; no guessing, rule 5), builds `ChangeSpec`, runs the dry run, and shows the impact report as the plan card. Approve applies it. `inspect_document` stays out of scope.
7. **UI** (F16/F18 style, DESIGN_SYSTEM): the plan card for a modify request renders the impact report (before → after table, affected features, "not analyzed" list with reasons, failure banner). Document page shows the linked change request on a revision and the report. Keep to existing components; no new primitives unless needed.
8. **Impact report schema** (logged in CONTRACTS as C18 via ADR D-032; additions only):
```json
{
  "report_version": 1, "change_request_id": "chg_...", "document": "plate", "base_revision_id": "rev_...",
  "change": {"feature_id": "hole_1", "parameter": "diameter", "old_mm": 8.0, "new_mm": 10.0},
  "outcome": "ok | failed", "error": null,
  "affected_features": [{"id": "hole_1_sketch", "type": "sketch", "relation": "edited|downstream", "state_before": "valid", "state_after": "valid", "changed": true}],
  "geometry": {"bounding_box_mm": {"before": [..], "after": [..]}, "volume_mm3": {"before": 0, "after": 0, "delta": 0},
               "holes": [{"before": {"diameter_mm": 8, "center_mm": [..]}, "after": {"diameter_mm": 10, "center_mm": [..]}}]},
  "validation": {"status": "pass|warn|fail", "checks": []},
  "warnings": [], "downstream": [{"kind": "assemblies", "status": "not_analyzed", "reason": "Assembly analysis is not available yet."}],
  "report_hash": "sha256:..."
}
```
   Never states safety, compliance or manufacturability (C14 rule).

## 4. Out of scope (do not build)

- Regulatory compliance judgments
- Cost or manufacturing analysis
- Changes on a bridge device, multi-parameter changes in one request, adding or deleting features, `inspect_document` intent
- Real analyzers for assemblies, drawings (they report `not_analyzed` until F23/F24)

## 5. Contracts touched

Adds C18 (impact report, change request states, routes) and a `change_request_id` field on revision records; C2 unchanged (uses `GEOMETRY_VALIDATION_FAILED`, `APPROVAL_REQUIRED`, `NOT_FOUND`, `INVALID_PARAMETERS`; stale uses `CONFLICT` if present, else ADR picks). Needs ADR D-032 and tests.

## 6. Tests required

- Pure unit (no FreeCAD): graph and `compare` on fixture inspections; analyzers return `not_analyzed` when unavailable; report hash stable; state machine rejects bad transitions.
- API with MockAdapter: create change → report stored → approve → new revision linked to the change request; reject leaves head unchanged; stale head → `stale`, nothing promoted; viewer cannot approve; cross-project denial; idempotency.
- FreeCAD: mounting plate hole diameter 8 → 10 mm: report lists the hole feature and its sketch, new volume is smaller by the expected amount (within tolerance), hole diameter 10 measured, source revision file hash unchanged until approval.
- FreeCAD: a change that breaks a downstream feature (e.g. plate thickness below a fillet or hole depth, or a sketch that no longer solves) is reported `failed` in the dry run and cannot be applied; no new revision.
- Unknown downstream artifacts appear as `not_analyzed`, never as an empty list.
- Agent: `modify_parameter` request with missing parameter → clarification; with all values → plan card is the impact report and approval is always required.
- Web: Vitest on report rendering; one Playwright flow on the stub adapter (screenshot light and dark).

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [ ] Impact report visible through the API and the UI (plan card and document page)
- [ ] Every applied change produces a new revision with the change request linked; the base revision is untouched
- [ ] Failed dry runs cannot be approved
- [ ] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- Impact report schema
- How to add a new downstream analyzer

- **Impact report schema:** CONTRACTS C18 (`report_version: 1`, `report_hash` over the canonical JSON). Python: `engineering/change_intelligence/models.py` `ImpactReport`; TypeScript: `ImpactReportData` in `apps/web/src/services/chat-api.ts`.
- **Add a downstream analyzer** (F23 assemblies, F24 drawings, exports, cross-document references): write `def analyze(ctx: AnalysisContext) -> DownstreamItem` and call `register("assemblies", analyze)` once at import (`engineering/change_intelligence/analyzers.py`). `ctx` has `inspection_before`, `edited_feature`, `document`, `base_revision_id`, `extra`. Return `status="analyzed"` with `items`, or `not_analyzed` with a reason. A raising analyzer becomes `not_analyzed` without its message. The UI already lists every kind, so no UI change is needed.
- **Entry points:** `ChangeService` (`backend/app/services/changes.py`), `run_dry_run` (`engineering/change_intelligence/dry_run.py`), `ServiceChangeGateway` (agent side). Routes `/projects/{pid}/changes` (C18). Roles: create engineer and above, decide reviewer and above.
- **Gotchas:** dry run and apply run inside the HTTP request (30 s cap per CAD call). Scratch documents `chg_*_base`, `_chg` and `_r` stay in the adapter workspace. Apply re-runs on a fresh stage, so an approval costs one more CAD run. The agent's approve runs `ChangeService` as the request creator, not the approver. One length parameter per request; `modify_parameter.new_value` takes lengths only. The bridge adapter cannot take part (no `DocumentImporter`). Hole sketches placed with `face: top` still sit on a fixed plane offset (F04 caveat, `SKETCH_PLANE_NOT_FOLLOWING`).
- **Measured (Linux, real FreeCAD, 14 KB plate):** one CAD call about 0.22 s, dry run about 0.7 s, apply about 1 s. Diameter 8 to 10 mm on the four-hole plate: volume delta -1130.97 mm3 (analytic value matches within 0.1 %).
- **UI test note:** the change dialog screenshot pins `created_by`, `decided_by` and `decided_at` in the response. Real ids and times changed how the description wrapped and shifted the text by 1 px (flaky before the pin; 6 of 6 full Playwright runs green after).
- **Tests:** unit 47 (`test_change_intelligence.py`), agent 13, API 19, FreeCAD API 4, FreeCAD adapter 4, executor cap 2, Vitest 12, Playwright 4.
