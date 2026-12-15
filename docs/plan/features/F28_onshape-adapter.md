# F28 — Onshape adapter

| | |
|---|---|
| Phase | 6 Multi-CAD |
| Depends on | F07, F10 |
| Spec depth | detailed |
| Branch | `feature/F28-onshape-adapter` |

> **Cold start.** Run `/start-feature F28`. Read `CLAUDE.md`, `PROGRESS.md`, `CONTRACTS.md` C7, C8, `CODEMAP.md`, then only section 2.

## 1. Goal

A second CAD adapter, `onshape`, that talks to Onshape's cloud REST API through the unchanged C7 `CADAdapter` protocol. It proves the contract and CAD-IR are CAD-neutral. It must pass the shared conformance suite and report honestly what Onshape can and cannot do.

## 2. Read first

- `docs/plan/CONTRACTS.md` C7, C8, C14, C15
- `cad_adapters/base/*.py`, `cad_adapters/freecad/adapter.py` (capability building, envelope conventions), `cad_adapters/mock/adapter.py`
- `tests/adapters/conformance.py`, `tests/adapters/test_conformance_mock.py`
- `scripts/gen_capability_matrix.py`, `docs/CAPABILITY_MATRIX.md`
- Onshape docs (checked 2026-12-15): Part Studios and features (`POST /api/vN/partstudios/d/{did}/w/{wid}/e/{eid}/features`), API limits (HTTP 429 with `Retry-After`, `X-Rate-Limit-Remaining`; thresholds unpublished; annual caps apply to API-key calls), response codes. The exact auth signing scheme and feature JSON are re-verified against the live docs while building; they are not restated here.

## 3. Build

Package `cad_adapters/onshape/`; no vendor SDK, only `httpx` (already a dependency; check before adding anything).

1. **Transport** (`client.py`): one class, `OnshapeClient`, takes an injectable `httpx` transport so tests replay fixtures and no test touches the network. Maps statuses to C2 codes: 401/403 `PERMISSION_DENIED`, 404 `DOCUMENT_NOT_FOUND`, 429 retryable (honors `Retry-After`, bounded retries, then retryable `EXECUTION_TIMEOUT`-class error with `details.retry_after`), 5xx and network errors retryable `SESSION_UNAVAILABLE`, timeout `EXECUTION_TIMEOUT`.
2. **Credentials**: access key and secret key only from environment (`ONSHAPE_ACCESS_KEY`, `ONSHAPE_SECRET_KEY`, optional `ONSHAPE_BASE_URL`). Never in config files, logs, error details or envelopes (a test greps for the secret). Missing credentials: `connect` fails `SESSION_UNAVAILABLE` with a message naming the variables, not their values.
3. **Document model**: an adapter document name maps to an Onshape document + workspace + Part Studio, kept in a small local index file in the workspace (`onshape_index.json`: name -> did/wid/eid, never credentials). A new target document creates an Onshape document. Source documents are never modified: an operation with a `source` first copies it to a new Onshape document (staged-copy rule 7). Versions are created only on export.
4. **Operation mapping** (`mapping.py`, pure functions, unit tested): `create_sketch` -> sketch feature, `add_pad` -> extrude (new), `add_pocket` -> extrude (remove), `add_hole` -> hole feature, `create_fillet`, `create_chamfer`. Primitives (`create_box`...) are `translated` (sketch + extrude). `modify_parameter`: `limited` (edit feature parameter through update feature) only if the fixtures prove it; else `unsupported`. Assembly and drawing operations: `unsupported` with a reason (out of scope). Each non-native row has a reason in the report. An unsupported operation fails `CAPABILITY_UNSUPPORTED` before any request; nothing is substituted.
5. **Inspect and validate**: read feature list status (`OK`, `ERROR`, `SUPPRESSED`) and mass properties / bounding box from Onshape, return the C15 inspection shape; `validate_document` runs the C14 checks that can be computed from those facts and marks the rest `unmeasured`, never pass.
6. **Export**: STEP through the translation endpoint (async: poll with a bounded wait); download is re-read for a STEP header and size; unknown format `EXPORT_UNSUPPORTED`. `formats.import` is `[]`.
7. **Registration**: adapter id `onshape`, registered but `available: false` without credentials in `GET /adapters`. No API or UI change otherwise.
8. **Parity report**: `scripts/onshape_parity.py` runs the flagship plate IR through the translator; on replayed fixtures it compares the Onshape feature requests with the FreeCAD operations (names, dimensions in mm) and, with the `onshape` marker and credentials, compares bounding box and volume within 0.01 mm and 0.5 % volume. Output `docs/plan/reports/F28_parity.md`; differences are also summarised in `docs/CAPABILITY_MATRIX.md`.

## 4. Out of scope (do not build)

- Onshape-specific features without a CAD-IR equivalent, FeatureScript authoring, configurations, assemblies, drawings, imports, OAuth flows
- Real-time collaboration, webhooks
- Any API, agent or UI change beyond listing the adapter

## 5. Contracts touched

None expected. If a status code mapping needs a new C2 code, stop and write an ADR first.

## 6. Tests required

- Unit (no network): client status mapping, retry and `Retry-After`, no secret in any log or envelope, mapping functions, document index, capability report with reasons.
- Conformance: `tests/adapters/test_conformance_onshape.py` against replayed fixtures, with the timeout case.
- Unsupported operations rejected and no request sent (asserted on the fake transport).
- Parity report generated for the flagship plate (fixture mode), marker `onshape` for the live run.
- Fixture honesty: this machine has no Onshape account, so fixtures in `tests/fixtures/onshape/` are **hand-written from the public documentation, not recorded from a live service**, and are labelled `synthetic` in a README and in the parity report. A live run (marker `onshape`) is the only thing that can show the real mapping works; it is not run in this feature unless the user supplies a test account.

## 7. Definition of done

- [ ] Capability matrix shows both adapters
- [ ] Parity differences documented in `docs/CAPABILITY_MATRIX.md`
- [ ] Conformance suite passes with fixtures; live run reported as run or not run
- [ ] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- Auth setup steps
- Operation mapping and known gaps

- **Auth setup:** create an API key in the Onshape developer portal (keys are stack-specific; an individual account may hold two). Set `ONSHAPE_ACCESS_KEY`, `ONSHAPE_SECRET_KEY` and, for an enterprise stack, `ONSHAPE_BASE_URL` (default `https://cad.onshape.com`). Nothing is read from a config file. Signing is the documented HMAC "request signature" scheme (`client.py`). `connect` and `health_check` send no request.
- **Files:** `cad_adapters/onshape/{client,mapping,adapter}.py`; fake server `tests/adapters/onshape_fake.py` (SYNTHETIC, hand-written from the docs, not recorded); tests `test_conformance_onshape.py` (13), `test_onshape_adapter.py` (29), `test_onshape_live.py` (1, marker `onshape`, NOT RUN); parity `scripts/onshape_parity.py` -> `docs/plan/reports/F28_parity.md`; ADR D-039.
- **Operation mapping (as built, narrower than the outline):** `add_pad` native (blind one-sided extrude NEW); `create_cylinder` translated (circle sketch + extrude); `create_box`, `create_sketch` (rectangles and circles, origin planes, no constraints or offsets), `add_pocket` (extrude REMOVE) limited because their JSON is not shown in the docs; `inspect_document`, `validate_document`, `export_document` (STEP only) limited. Unsupported: `add_hole`, `create_fillet`, `create_chamfer`, `create_sphere`, `create_cone`, `modify_parameter`, assemblies, drawings, `save_document`. The flagship plate stops at `add_hole` on Onshape.
- **Gaps and gotchas:** (1) Nothing was run against real Onshape; unverified: rectangle line JSON, `Top`/`Right` plane ids, `REMOVE`, sketch coordinates in meters, mass-properties units (SI assumed), the element-list reply that finds the Part Studio, `export/step` body `{"storeInDocument": true}`, the `ERROR` feature status value. (2) No bounding box endpoint is documented: `bbox_mm` is null and that check is `unmeasured`. (3) No copy endpoint is documented: a change replays the source's steps into a new Onshape document (index `<workspace>/onshape_index.json`); with the 2,500 calls a year on free accounts this is expensive. (4) Onshape documents created by tests or runs are never deleted (except a half-built one on failure). (5) A first live run should be `python -m pytest -m onshape` then `python scripts/onshape_parity.py`.
