# F32 — Assembly validation that cannot pass an unsolved assembly

| | |
|---|---|
| Phase | 7 Release (follow-up to the beta) |
| Depends on | F23 (DONE), F31 (DONE) |
| Spec depth | detailed |
| Branch | `feature/F32-assembly-validation` |

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F32`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

## 0. Diagnosis (done 2026-12-16 during F31; reproduced, not guessed)

**Observed.** On FreeCAD 1.0.0 (Debian package in the container image) the two-block example (`examples/two_part_assembly`, fixed joint) ends with block B at (0..10, 0..10, 0..10), inside grounded block A (0..20, 0..20, 0..10), while `inspect_assembly` reports `solver ok`, `joint_satisfied_j1` gap 0.0 mm, 0 degrees of freedom and `validation: pass`. Interference is (correctly) found when asked. On FreeCAD 1.1.4 the same calls give B at (5..15, 5..15, 10..20).

**Cause 1, why the pose is wrong.** `_op_add_joint` (`cad_engine/runtime/freecad_runtime.py`, about line 2433) sets `joint.Reference1 = [link_a, [face, face]]` and then `joint.Placement1 = joint.Proxy.findPlacement(joint, joint.Reference1, 0)` (same for 2). On 1.1.4 that returns the face frame: block A top face (10, 10, 10), block B bottom face (5, 5, 0). On 1.0.0 `Joint.findPlacement` delegates to `UtilsAssembly.findPlacement(ref, ignoreVertex)` and returns **identity** for this reference form. Probed on 1.0.0, all identity: `[link, [Face6, Face6]]`, `[link, ["Box.Face6", ...]]`, `[link, [Face6, Face6.Vertex1]]`, `[link, [Face6, Vertex1]]`, root-path forms through the assembly object. On 1.1.4 the Vertex forms give the vertex position (0, 0, 10) and the stored form gives the face centre. The saved document on 1.0.0 shows `Placement1 = Placement2 = (0,0,0)`, so the joint ties the two component origins together, they already coincide, and the solver (code 0) correctly has nothing to do.

**Cause 2, why validation passes.** `_joint_measure` (about line 2098) computes the gap as `(Reference1[0].Placement * joint.Placement1) - (Reference2[0].Placement * joint.Placement2)`: it reads the **same stored frames the solver was given**. The check proves "the solver satisfied the joint as stored", not "the joint stored is the one the person asked for". With identity frames it is satisfied trivially. The check is circular. It does catch the case it was built for (F23: a second, impossible fixed joint on 1.1.4, where the frames are valid).

**Not the pose readback.** Component bounding boxes and positions (`_component_rows`) were read correctly (B really is at the origin). Nothing compares them with what the joint was meant to do.

**Not diagnosed.** Whether any reference form makes 1.0.0 compute frames; whether other 1.0.x builds behave the same (only Debian's `1.0.0+dfsg-8+deb13u3` was run); whether 1.1.0 to 1.1.3 differ from 1.1.4.

**Spike result (2026-12-16, step 1).** Two `Part::Box` blocks, a fixed joint, three reference forms, run in the image (1.0.0) and on the host (1.1.4). `ref` is what is assigned to `Joint.Reference1/2`; "frames" are `findPlacement`'s result.

| `ref` | 1.0.0 frames | 1.0.0 B after solve | 1.1.4 frames | 1.1.4 B after solve |
|---|---|---|---|---|
| `[link, [Face, Face]]` (current) | identity | (0,0,0) wrong | face | (5,5,10) right |
| `[link, ["<link>.Face", ...]]` | face | (0,0,0) wrong | face | (5,5,10) right |
| `[assembly, ["<link>.Face", ...]]` | face | **(5,5,10) right** | face | (0,0,0) wrong |

- 1.0.0's `UtilsAssembly.getObject` needs `<object>.<element>` sub-names looked up in `ref[0].Document`; a bare `Face6` returns no object, hence identity.
- **No form works on both versions.** The solver needs the assembly-rooted form on 1.0.0 and the link-rooted form on 1.1.4. Every failing row returned solver code 0.
- **Step 2 (own frames) does not fix 1.0.0**: the second row has correct frames and the block still does not move.
- Rows 2 (1.0.0) and 3 (1.1.4) are correct frames with an unsolved pose: the current stored-frame check *would* report a gap there; the face-geometry check of step 3 must too.
- Not tried: revolute and slider, the reopen-and-re-solve path of `inspect_assembly`, other 1.0.x or 1.1.x builds. With the assembly-rooted form `Reference1[0]` is the assembly, so code reading `Reference1[0].Name` / `.Placement` (`_joint_measure`, `_joint_report`, `_op_place_component`) must take the link from the sub-name.

**Current containment.** The FreeCAD adapter reports assembly and drawing operations as `unsupported` below 1.1 (`MIN_ASSEMBLY_DRAWING_VERSION`, ADR D-042). That hides the defect on a known-bad version; it does not make validation trustworthy on any other version. The reproduction is `tests/e2e/test_assembly_old_freecad.py` (marker `integration`, `xfail(strict=True)`, needs Docker).

## 1. Goal

`add_joint` and `inspect_assembly` must never report `pass` for an assembly in which a joint's two selected faces are not where the joint says they are, on any FreeCAD version. Then, and only then, the assembly gate for FreeCAD 1.0.x is lifted (or kept, with the measurement showing why).

## 2. Read first

- `engineering/assembly_engine/verify.py`, `engineering/assembly_engine/` (pure code, DoF and interference)
- `cad_engine/runtime/freecad_runtime.py`: the assembly block (about lines 1910 to 2480: `_select_face`, `_joint_measure`, `_joint_checks`, `_op_add_joint`, `_op_inspect_assembly`)
- `tests/adapters/test_assembly_freecad.py`, `tests/unit/test_assembly.py`, `tests/e2e/test_assembly_old_freecad.py`
- `docs/plan/CONTRACTS.md` C14 (assembly check ids) and C15 (assembly model); `docs/plan/DECISIONS.md` D-034, D-042
- `examples/two_part_assembly/`, `Dockerfile`

## 3. Build (in this order)

1. **Spike on 1.0.0, time-boxed, reported before building.** In the image, find out whether any reference form makes `findPlacement` return a face frame. Read `UtilsAssembly.findPlacement` in the installed 1.0.0 (`inspect.getsource`). Record the finding in the spec (section 0). If one works, the runtime may use it for 1.0.x only; if none does, step 2 stands alone.
2. **Own connector frames, same on every version.** Compute `Placement1/2` from the selected face's geometry in the component's local frame (face centre, outward normal; in-plane rotation chosen deterministically) instead of `findPlacement`. On 1.1.4 the result must equal `findPlacement`'s (test: all existing assembly tests give the same poses within 0.01 mm and 1e-6 in the axes). Keep FreeCAD's rotation if it is valid, so that behaviour on 1.1.4 does not change.
3. **An intent check that does not read the joint's stored frames.** After the solve, measure from the **faces themselves** in world coordinates (face centre and normal through the link's placement): fixed and revolute need the two centres to coincide (revolute: on the axis) and the normals anti-parallel; slider needs normals anti-parallel and the offset along the free axis only. New check id `joint_faces_<joint_id>` next to the existing `joint_satisfied_<id>`; both must pass. Pure arithmetic goes in `engineering/assembly_engine/verify.py` with unit tests; the runtime only measures. This is an additive C14 change: ADR first (rule 10).
4. **Remove the circularity on purpose.** Add a unit test that feeds the check a joint whose stored frames are identity and whose faces are apart, and asserts `fail`. Prove each new check red against the old behaviour (failing-first log in the spec's handoff), as in F30.
5. **Gate.** Split `MIN_ASSEMBLY_DRAWING_VERSION` into an assembly threshold and a drawing threshold (drawing on 1.0.0 failed *loudly*, at the edge-count check; it is a separate question and stays gated unless investigated). Lower the assembly threshold only if the xfail test passes on 1.0.0 in the image; then delete the xfail marker (strict xfail forces this). If it cannot be made to pass on 1.0.0, keep the gate and say why in the ADR.
6. **Docs.** Update `docs/user/KNOWN_LIMITATIONS.md`, `docs/user/QUICK_START.md` (the Compose image note), the clean-install expectations in `scripts/clean_install_test.py`, and PROGRESS (close the F31 high-severity row).

## 4. Out of scope (do not build)

- New joint types, solver diagnostics, degrees of freedom from FreeCAD (F23 limits stay)
- Pinning or replacing FreeCAD in the image (a decision for the user; options in D-042)
- Fixing TechDraw on 1.0.0
- Any change to the validation of non-assembly operations

## 5. Contracts touched

C14: one new assembly check id `joint_faces_<joint_id>` (additive, ADR D-044 or next free number, version bump, updated tests). No other contract changes. If step 2 changes any reported pose on 1.1.4 by more than the tolerances above, stop and report.

## 6. Tests required

- Unit (no FreeCAD): the pure intent check (fixed, revolute, slider, tolerance edges, identity-frames-but-faces-apart fails, NaN or missing faces fail closed).
- `tests/adapters/test_assembly_freecad.py` (marker `freecad`): existing tests unchanged and passing on 1.1.4; new: the conflicting second joint is still reported, the two-block example still seats B at (5..15, 5..15, 10..20).
- `tests/e2e/test_assembly_old_freecad.py` (marker `integration`): passes on 1.0.0 (xfail removed) or stays xfail with the reason recorded.
- Mutation checks: break each new check (return pass) and show a test fails; revert.
- Full run: baseline is the count at the end of F31 (1945 passed, 6 skipped; the new test is `xfailed`/deselected).

## 7. Definition of done

- [x] Spike result written into section 0
- [x] `add_joint` cannot return `pass` when the selected faces are apart, on 1.1.4 and on 1.0.0 (container run)
- [x] ADR for the C14 addition; CONTRACTS version bump; tests updated
- [x] xfail test passes or is kept with a written reason; gate updated accordingly
- [x] User docs, PROGRESS (F31 high row closed or re-scoped), CODEMAP updated
- [x] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint and format clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Built 2026-12-16; step 2 dropped by user decision.

- **What changed:** `joint_faces_<id>` (runtime `_joint_face_check`, `_face_in_world`; app `face_check`; mock); joint reference rooted at the assembly on 1.0 (`_joint_reference`, `_reference_link`); gate split (assemblies 1.0, drawings 1.1); C14 and contracts 1.15; ADR D-044.
- **Red first:** the unit tests failed on the missing `face_check`. In the 1.0.0 image with the gate bypassed and the old reference form, `add_joint` was refused with only `joint_faces_j1` failing (fixed and revolute 12.247 mm, slider 7.071 mm sideways) while the old stored-frame checks passed.
- **Mutation checks:** app rule, runtime rule, runtime wiring, mock wiring and the 1.0 reference form each broken in turn; all caught. Beware stale `.pyc` when mutating a file twice within a second (`PYTHONDONTWRITEBYTECODE=1`).
- **On 1.0.0:** 15 of 15 `test_assembly_freecad.py` tests passed in the image (run by hand with pytest installed into a container; not part of any automated run). The automated proof is `tests/e2e/test_assembly_old_freecad.py` (three joint types) and the clean-install script.
- **Open:** rotation about the face normal is not checked; other 1.0.x and 1.1.x builds not run; drawings on 1.0.0 not investigated; a container build is not part of the `python` CI job.
