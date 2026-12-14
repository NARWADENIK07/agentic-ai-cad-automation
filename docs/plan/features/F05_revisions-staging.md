# F05 — Staging, snapshots and revisions

| | |
|---|---|
| Phase | 1 CAD core |
| Depends on | F02 |
| Spec depth | detailed |
| Branch | `feature/F05-revisions-staging` |

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F05`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

## 1. Goal

Never touch the user's source file. Stage, operate, validate, then explicitly promote to a new revision. Roll back cleanly on failure.

## 2. Read first

- `cad_engine/document_manager/`
- `docs/plan/CONTRACTS.md` C1, C2, C4, C13
- `docs/plan/CODEMAP.md`

## 3. Build

- Workspace layout: `<workspace>/<project>/<document>/revisions/r0001.FCStd …` plus `manifest.json` (revision id, parent, sha256, adapter id and version, operation ids, validation report reference, created_at, actor).
- `stage(document, revision)` copies to a staging area. All operations run on the staged copy.
- `promote(staging)` writes the next revision only if validation passed (or an explicit override is recorded). `discard(staging)`. `rollback_to(revision)` creates a new revision pointing at an older one; history is append-only.
- Per-document lock with stale-lock detection. Contention returns `DOCUMENT_LOCKED`.
- Explicit overwrite flag; nothing is ever overwritten without it. Handle unsaved changes explicitly.
- `RevisionStore` interface with a filesystem implementation (the DB-backed one comes in F11).
- Checksums verified on read. A mismatch is an error, never silent.

## 4. Out of scope (do not build)

- Database persistence (F11)
- Conflict merging between users
- Cloud storage

## 5. Contracts touched

Uses C1, C2, C4, C13. Adds the manifest format (record it in CODEMAP).

## 6. Tests required

- A failure mid-operation leaves the source revision byte-identical
- Promote creates revision n+1 with the correct parent
- Tampered file → checksum error
- Lock contention returns `DOCUMENT_LOCKED`; a stale lock is recovered
- A killed process leaves no half-promoted revision
- Path traversal rejected

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [ ] The source file is never modified by any operation path (test proves it)
- [ ] Promotion is only possible through `promote`
- [ ] Manifest format documented
- [ ] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- Workspace layout and manifest schema
- How callers stage, run, promote, discard
- RevisionStore interface for the DB implementation

- **Package:** `storage/revisions/` (`FilesystemRevisionStore`, `RevisionStore` protocol). Decision: D-016. Manifest fields: see CODEMAP row for `models.py`.
- **Layout:** `<workspace>/<project>/<document>/manifest.json`, `revisions/r0001.FCStd`, `revisions/r0001.validation.json`, `staging/<stg_id>/documents/working.FCStd`, `.lock`.
- **Caller flow:** `init_document(project, doc, file, actor=)` -> `st = stage(project, doc)` -> `PrimitiveExecutor(Path(st.directory)).execute(op, params, document_name="next", source_document="working")` -> `advance_staging(st, <dir>/documents/next.FCStd)` (repeat per step) -> `promote(st, actor=, validation_report=<C14>, adapter_id=, adapter_version=, operation_ids=)` or `discard(st, force=True)` on failure. `rollback_to(project, doc, revision_id, actor=)` appends a new revision.
- **Errors:** raises `CADError`. `DOCUMENT_LOCKED`, `DOCUMENT_NOT_FOUND`, `NOT_FOUND`, `CONFLICT` (stale base, existing document, unsaved changes), `VALIDATION_FAILED` (no passing report, no override), `INVALID_PARAMETERS` (bad name/path), `INTERNAL_ERROR` with `details.reason` `CHECKSUM_MISMATCH`.
- **For F11:** implement the `RevisionStore` protocol methods in `store.py`; keep the same error codes. Promote must stay atomic (file first, manifest/row last).
- **Gotchas:** the legacy `DocumentManager` and `output/` flow do not use the store yet (F07 wires the adapter). The stale-lock pid check is POSIX only. Staging is not auto-cleaned if a caller crashes; no garbage collector yet.
