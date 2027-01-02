# F39 — Text-to-CAD v2: model-proposed feature graphs

| | |
|---|---|
| Phase | 9 General modeling |
| Milestone | M9 |
| Depends on | F36, F38 |
| Status | **In progress since 2026-12-31. Steps 1 to 3 are done and experimental, off by default** (`whole_parts` is off for every model), in `main` since 2027-01-02 at `ff82983` (pull request 29, a fast-forward of 10 separate commits, tag `F39-steps-1-3-done`); step 5a is done on Linux with hand-written drafts, not made by a model (2027-01-02), in `main` at `adea1ac`; step 4a (the plan card) is done, in `main` since 2027-01-02 at `526a8fd` (pull request 32, a fast-forward, tag `F39-step-4a-done`); steps 4b and 5b are not started. Release conditions: (c) met with limits, on Linux; (d) met for the web app only; the server does not check ticks; (a) L-28 and (b) a model that reaches the target are open. Step 2 was measured with local models, target missed; the cloud measurement is parked as "not run: no API access" (2027-01-01) |
| Spec depth | detailed: part B, below the outline; plan of step 2: part C |
| Branch | `feature/F39-text-to-cad-v2` for steps 1 to 3; step 5a on `feature/F39-step-5a`; step 4a on `feature/F39-step-4a`, from `main` at `adea1ac` |
| Estimated size | L (2 to 3 sessions in the outline; five sessions since D-103) |
| Decisions | D-103 |

> **Outline spec** from the v2 blueprint (`docs/plan/BLUEPRINT.md`, 2026-12-17). `/start-feature F39` inspects the code, rewrites this file into a detailed spec with the same headings, and waits for a go-ahead before building (WORKFLOW.md). Cold start: read `CLAUDE.md`, `PROGRESS.md`, `CONTRACTS.md`, `CODEMAP.md`, then only section 2.
>
> **Since 2026-12-31 the detailed specification is part B,** after section 9. Sections 1 to 9 are the outline and are kept as they were. Where the two differ, part B counts (B15 lists the differences). Part C is the plan of step 2.

## 1. Goal

**Business objective.** Chat builds only mounting plates, boxes and cylinders from fixed field lists. Let the model propose a CAD-IR 0.3 feature graph (data, never code) for any part the vocabulary can express; deterministic code checks provenance, completeness, units, references, capability and rules; missing critical values become questions.

**User workflow.**

1. User: 'Flange OD 120, bore 50, thickness 15, six M8 clearance holes on a 90 PCD'.
2. The agent classifies `create_part` and drafts an IR where every number carries the span of user text it came from.
3. Checks run: schema, DAG, references, units, capability, rule packs; a critical value without a verified source becomes a question.
4. The plan card shows the feature tree and each parameter's source; the user approves.
5. Build, independent validation against expectations derived from the IR, and a revision that stores the IR.

## 2. Read first

- `agent_core/graph/`
- `agent_core/requirements/`
- `agent_core/planning/`
- `cad_ir/` (0.3 from F38)
- `docs/plan/reports/F36_model_eval.md`
- ADR D-020, D-021

## 3. Build

### Functional requirements

- Intent taxonomy v2: `create_part`, `create_from_family` (the three existing families kept), `modify_part` (F40), `inspect_part`, `knowledge_question` (F35), `create_drawing` (calls the F33 service), `unsupported`.
- IR drafting with the JSON Schema of CAD-IR 0.3; provenance by verified spans (a number must appear in the user's text or a confirmed answer; D-020 pattern).
- Critic: rule packs plus built-in warnings (minimum wall, hole edge distance); warnings never block unless a rule pack says so.
- Expectations derived from the IR (bounding box, hole counts and diameters, analytic volume when available).
- The IR is stored on the revision; the plan card renders the feature tree.

### Non-functional requirements

- Invented-value rate 0 on the eval suites (blocking).
- Plan-valid rate and question count per request reported for the default model.
- Model can be swapped by configuration only.

### Backend tasks

- Graph nodes `draft_ir`, `check_ir`, `clarify_ir`; planning from IR; IR persistence.

### Frontend tasks

- Plan card feature tree; parameter source chips; clarification for IR fields.

### CAD integration tasks

- None new (F38 vocabulary).

### Database changes

- `cad_revisions.design_ir` JSON nullable and `design_ir_hash` CHAR(64) (migration).

### API changes

- Request and revision views carry `design_ir` (additive).

## 4. Out of scope (do not build)

- Assemblies from text (F43).
- Free-form surfaces.

## 5. Contracts touched

- C6 usage note (model-proposed IR is data and goes through the same validation); C9 new intents; C15 revision IR (ADR).

## 6. Tests required

### Unit

- Provenance verifier; IR completeness; derived expectations; intent routing.

### Integration

- Golden suite of 50+ prompts with recorded fake-provider answers; live eval with the F36 harness (report).

### End to end

- Five reference prompts (flange, enclosure, shaft, bracket, spacer) end to end on real FreeCAD on Windows through the web app.

### Acceptance criteria

- Eval report: invented-value rate 0; plan-valid rate at or above the target set from the F36 baseline (recorded before building); the five reference prompts validated on Windows.

## 7. Definition of done

- Every test listed in section 6 passes; existing tests do not regress (collected test ids compared with the previous `Fxx-done` tag).
- Surface rule: the capability is reachable from the API and the web app (and the agent where section 3 says so). Engine-only reach needs an explicit line in section 4.
- Real acceptance: anything that touches CAD is proven on real FreeCAD on Linux **and** on the CH-1 Windows machine (deferred, unverified; Linux acceptance is mandatory, see PROGRESS Open issues), inspected in a fresh process. MockAdapter results never count as acceptance.
- `ruff check .`, `ruff format --check .` and (for web changes) `tsc --noEmit` are clean; `docs/openapi.json`, `apps/web/src/services/api-schema.ts` and the capability matrix are regenerated when they change.
- Errors use the C2 codes and the C1/C11 envelopes; no secrets in logs; untrusted content stays data.
- ADR (if any contract or decision changed), CONTRACTS version bump, CODEMAP, PROGRESS (with evidence in the Tests column), user docs and known limitations updated; committed and tagged.

## 8. Handoff

Record in PROGRESS: evidence per platform (Linux, Windows), measured numbers named in section 6, open issues found, and which later features this unblocks.

## 9. Complexity and risks

Estimated complexity: **L (2 to 3 sessions)**.

| Risk | Handling |
|---|---|
| Model quality | Measured first (F36); fall back to family intents when the draft fails checks twice. |
| Too many questions | Question count is a reported metric; prompts tuned only against measured failures. |

---

# Part B: detailed specification (step 0, 2026-12-31)

Written from the code at `46a00e5`. No program of the project and no test was run for it, except the build map tests. The decisions are in D-103. **Where part B and the outline above differ, part B counts;** section B15 lists the differences. Six points were proposed here first; the owner approved them on 2026-12-31 (section B16).

## B1. Purpose in plain words

Today the chat builds plates with holes, boxes and plain cylinders. "Make a flange" is refused.

After F39 a person writes: "Flange 120 mm outside, 50 mm bore, 15 mm thick, six 9 mm holes on a 90 mm bolt circle."

1. The model drafts the part as a list of features and values. It delivers data, never code.
2. Code checks that every number comes from the person's words.
3. What is missing or unclear becomes a question.
4. The person sees the features, every value and where it came from, ticks what was assumed, and approves.
5. FreeCAD builds the part. A separate measurement compares it with the plan.
6. The design is saved with the revision.

**Rules that hold in every step:** a missing value stays unknown and is asked; the model never executes anything; an exit code is not proof; no new dependency.

## B2. What the code has today

- **Operations and CAD-IR 0.3 exist** (`cad_ir/models/part.py`, `cad_ir/translators/to_operations.py`), with hand-written parts in `tests/fixtures/cad_ir/`.
- **The model cannot answer in CAD-IR 0.3.** `Feature.parameters` is an open field, and `strict_schema` in `llm_gateway/schema.py` refuses the schema of `PartIR`. F39 needs a small format of its own.
- **`check_expectations` in `agent_core/execution/measure.py` compares every hole with one diameter** and holes only by X and Y. A flange with a 50 mm bore and 9 mm holes would fail; a hole in an upright wall could not be placed.
- **The plan can tick only numbers.** `PlanParameter` has a number and a unit. "In the center" and "goes through" have no place in it.
- **Shapes are refused by word lists** (`agent_core/requirements/shapes.py`). They stop an L-shaped bracket from being built as a solid block. That protection has to survive.
- **There is no table of clearance holes.** `cad_engine/schemas/threads.py` has only tapping drills.
- **The gateway already repairs once** when an answer does not fit the format (`structured` in `llm_gateway/service.py`).
- **No plan-valid rate was ever measured.** F36 measured fixed fields, not whole parts.
- **The newest migration in the code is `0012_assistant_tokens.py`.** The next is 0013.

## B3. The draft format for the model

New package `agent_core/drafting/`. The answer of the model is a `PartDraft`:

- `features`: list of `{id, type}`, in building order.
- `values`: list of `{feature, key, number | null, unit | null, quote | null}`. `quote` holds the exact words of the request.
- `choices`: list of `{feature, key, choice, quote | null}`, for words such as "top" or "outside".
- `not_expressible`: list of quotes that the format cannot say. One entry leads to a refusal.

Example, for the flange of B1 (shortened):

```json
{
  "features": [
    {"id": "base", "type": "disc"},
    {"id": "bore", "type": "hole"},
    {"id": "bolts", "type": "hole_circle"}
  ],
  "values": [
    {"feature": "base", "key": "diameter", "number": 120, "unit": "mm", "quote": "120 mm outside"},
    {"feature": "bore", "key": "diameter", "number": 50, "unit": "mm", "quote": "50 mm bore"},
    {"feature": "bolts", "key": "count", "number": 6, "unit": null, "quote": "six 9 mm holes"}
  ],
  "choices": [],
  "not_expressible": []
}
```

**What the model cannot say, because the format has no field for it:** where a value came from (`source`), whether it is confirmed, coordinates that it calculated, an operation, a file, a CAD system.

**Feature types of the first version:**

| Type | Values | Choices |
|---|---|---|
| `block` | length, width, height | |
| `disc` | diameter or radius, height | |
| `section` (one step of a turned part, in order along the axis) | diameter or radius, length | |
| `angle` (L-shaped bracket) | two leg lengths, thickness, width | legs measured outside or inside |
| `boss` (also a hub) | diameter or radius, height, position | on which face, in the center |
| `hole` | diameter or radius, depth, position, counterbore diameter and depth, countersink diameter and angle | thread size, clearance or tapped, through, in the center, on which face |
| `hole_circle` | count, diameter or radius of the circle, start angle, and the values of `hole` | as `hole` |
| `corner_holes` | count, distance from the edges, and the values of `hole` | as `hole` |
| `keyway` | width, depth, length, distance from the end | length overall or between centers |
| `shell` | wall thickness | open side, sizes outside or inside |
| `fillet`, `chamfer` | radius or size | upright edges, top outline, bottom outline |

The first feature is a `block`, a `disc`, an `angle` or a row of `section`. There is exactly one such base.

**The names,** fixed by the tests of step 1. A field is written `feature.key`, for example `base.diameter` or `bolts.spread`; the first part is the id that the draft gives its feature.

| Type | Keys of the values | Keys of the choices |
|---|---|---|
| `block` | `length`, `width`, `height` | |
| `disc` | `diameter` or `radius`, `height` | |
| `section` | `diameter` or `radius`, `length` | |
| `angle` | `leg_flat`, `leg_upright`, `thickness`, `width` | `legs_measured`: outside, inside |
| `boss` | `diameter` or `radius`, `height`, `x`, `y`, `angle` | `on`, `position`, `corner` |
| all three hole types | `diameter` or `radius`, `depth`, `counterbore_diameter`, `counterbore_depth`, `countersink_diameter`, `countersink_angle` | `thread`: M8 and so on; `use`: tapped, clearance; `extent`: through, one_wall, blind; `on` |
| `hole`, in addition | `x`, `y`, `angle` | `position`, `corner`; `side` (of a leg): outside, inside |
| `hole_circle`, in addition | `count`, `circle_diameter` or `circle_radius`, `start_angle`, `x`, `y` | `position`, `corner`; `spread`: all_round, part |
| `corner_holes`, in addition | `count`, `edge_distance` | `corner`: outside, inside |
| `keyway` | `width`, `depth`, `length`, `end_distance`, `angle` | `length_measured`: overall, centers; `from_end`: first, last; `distance_to`: edge, center |
| `shell` | `thickness` | `open_side`, `sizes`: outside, inside |
| `fillet`, `chamfer` | `radius`, `size` | `edges`: upright, top_outline, bottom_outline |

- `on` and `open_side`: top, bottom, front, back, left, right; `on` also inside_floor, flat_leg, upright_leg.
- `position`: center, from_center, from_corner, from_end_and_side. From a corner, `x` and `y` are measured from the left front corner. `corner` says which one in a hollow part: outside, inside. From the center, `x` is the distance and `angle` its direction.
- `one_wall`, `side`, `angle` and `distance_to` were added in step 1. Without them the choice would have been made silently.
- Several equal bosses are several `boss` features. One written size serves them all when the request says "each", "both" or "all".

**Fits the cloud format rules.** Every field is required, only four fields allow null, there is no open map, no nesting in itself and no number limit. Anthropic's rules, read on 2026-12-31, forbid open maps and allow at most 16 fields with null on models up to 5.5. That the format is accepted is not verified, because no cloud call was made. The capital letters of a listed word may differ on those models, so code ignores case there.

## B4. From the draft to CAD-IR 0.3

`agent_core/drafting/to_part_ir.py`, a pure function without a model. It takes the checked draft and the answers and returns a `PartIR`, which `translate_to_operations` turns into operations as today.

| Draft | CAD-IR 0.3 |
|---|---|
| `block` | `rectangle_sketch`, `extrude` |
| `disc` | `circle_sketch`, `extrude` |
| row of `section` | one `sketch` with the half profile, `revolve` by 360 degrees |
| `angle` | one `sketch` with the L outline, `extrude` |
| `boss` | `boss` |
| `hole`, `corner_holes` | `hole` with calculated positions |
| `hole_circle` | `hole`, `polar_pattern` |
| `keyway` | `datum_plane`, `sketch` with a slot, `pocket` |
| `shell` | `shell` |
| `fillet`, `chamfer` | the same, with a stored edge rule and its count |

- **Code sets the source of every value:** `user` for a checked number of the request or an answer, `derived` for a calculated one, `default` only for the three layout facts. No dimension is `default`.
- **Calculating is allowed, guessing is not.** A radius from a diameter, or hole positions from an edge distance, are `derived` and shown as calculated. The 360 degrees of a turned part belong to its shape and are no assumption.
- **Position in space:** the part stands on the XY plane with Z up, as today. This moves the part and changes no size.
- **Bolt circle, a convention and not an assumption (D-103):** the first hole lies on the X axis, just as the part stands on the XY plane. This applies only when all of these are true:
  - the part is round (its base is a `disc` or a row of `section`);
  - it has no keyway;
  - it has no other feature off the axis, for example an off-center hole or a second bolt circle;
  - the request states no angle for it.

  This is one case of a general rule (D-103): a position angle is a convention only when turning the whole part about its axis gives the same part.

  The plan card then shows "Convention: first hole on the X axis", without a tick. If one condition fails, the start angle is asked. An angle that the request clearly states as the start angle is already the answer and is used as the person's value; if it is unclear what a stated angle belongs to, it is asked.
- **Keyway, the second convention (D-103):** the keyway lies on the negative Y axis, when all of these are true:
  - the shaft is round (its base is a `disc` or a row of `section`);
  - it has one keyway;
  - nothing else is off the axis;
  - the request names no position for it.

  The plan card then shows "Convention: keyway on the negative Y axis", without a tick. If one condition fails, for example with two keyways or a stated position, the position (`angle`) is asked.
- **Unknown stays null.** A null blocks its feature in `PartIR`, so a forgotten question cannot become a part.
- The limits of `AI_AGENT_ARCHITECTURE.md` apply: at most 200 features and 500 parameters.

## B5. The source checks

`agent_core/drafting/check.py`. It uses `requirements/verify.py` and `numbers.py` and extends them. In this order:

The function is `check_draft(draft, request)`. It returns a `DraftCheck` with `values`, `choices`, `questions` (`field`, `reason`, `question`, `choices`), `assumed`, `conventions`, `problems`, `refused` and `smallest_gap`. `apply_answers(check, answers)` fills in answers and runs the checks again; `to_part_ir(check, answers, name=)` makes the part. The reasons of a question: `missing`, `not_in_request`, `other_meaning`, `unit_missing`, `unit_wrong`, `number_used_twice`, `number_not_used`, `conflict`, `not_stated`, `no_such_thread`, `geometry`, `two_walls`, `position_matters`, `not_round`.

1. **Format:** known types and keys, unique ids, one base, every value belongs to a feature.
2. **Quote:** `quote` is in the request, word for word. Case and spaces do not count.
3. **Number:** the number is in the quote, as a digit or a word ("six").
4. **Unit:** the unit is written in the request (mm, cm, m, in, ft; degrees for angles). It is not added by the model.
5. **Meaning:** the words near the number fit the key. "Radius 60" is never a diameter of 60. "On a 90 mm circle" is never a hole size.
6. **Used once:** one written number fills one key. The exceptions are words such as "each", "both", "all" and "square".
7. **Nothing left over:** a number of the request that no value uses becomes a question.
8. **Conflicts:** two different values for one thing are asked, never chosen (D-078).
9. **Choices:** a choice needs a quote with words that mean it. A choice without such words is dropped and asked. **"From the corner" of a hollow part** (a part with a `shell`) needs the words "outside corner" or "inside corner", or words like them ("outer left front corner"); it is never read silently as the outside corner. "Inside floor" and "outside 100 mm" do not say which corner. On a solid part there is one corner, and nothing is asked. **"From the edges" of corner holes** follows the same rule on the inside floor and the four walls of a hollow part: it needs words such as "from the inside edges" or "from the outer edges" (since step 2). **The words have to speak of the feature itself** (since Stop B, `owner.py`): "eight holes go through" says nothing about the bore. A feature is known by its own numbers and its thread. Words that stand with another feature are dropped and asked.
10. **Geometry:** a hole lies in the material, a bore is smaller than its part, a wall fits twice into the size. If not, the person is asked.
11. **Buildable:** `translate_to_operations` and the capability check pass.

A value that fails check 2, 3 or 5 is dropped. It is not repaired by code, so it becomes unknown and is asked.

**Warnings never block.** The smallest wall and the smallest distance of a hole to an edge are calculated and shown. A limit for them comes only from a rule pack of the project; the studio has none of its own.

## B6. The questions

- Code writes the questions from fixed sentences. The model writes none.
- All questions come in one card. Today's limit of 3 rounds stays.
- **Always asked when not stated:** every dimension, unit, angle and count; tapped or clearance for "M8 holes"; the diameter of a clearance hole; whether the sizes of a hollow part are outside or inside; the open side of a shell; whether the legs of an L-shaped bracket are measured outside or inside; whether the length of a keyway runs between the centers of its ends or over its full length, and whether its distance is measured to its edge or to the center of its end; whether a hole in a hollow part goes through one wall or both; whether "from the corner" of a hollow part means the outside corner or the inside corner (both are offered); whether corner holes "N mm from the edges" on the inside floor or a wall of a hollow part are measured from the outside or the inside edges (not asked for holes from the underside or the top, or on a solid part); the face and the position of a hole, boss or keyway; which edges are rounded.
- **Assumed and ticked, only these three** (D-103, point 7):
  - the bore is in the center;
  - the bolt circle goes all the way round;
  - the hole goes through.
- An assumption is made only when the request says nothing about it. "Blind", "off center", "half circle" or any depth or position rules it out. If it is unclear, it is asked.
- "The bore is in the center" is for one bore in the base. The position of a hub is asked.
- **The first hole of a bolt circle on the X axis is a convention, not a fourth assumption.** It has no tick and no question while the conditions of B4 hold. If one fails, the start angle is asked. A start angle that the request states is used.
- **One off-center hole in a round part is asked for its direction.** This is deliberately stricter than the general rule for conventions, which would allow one: turning the part would give the same part. It is reviewed after step 2, with the measured number of questions per request.
- **The place of a keyway around a round shaft is the second convention.** It has no tick and no question while the conditions of B4 hold: one keyway, a round shaft, nothing else off the axis, no stated position. If one fails, the position is asked, also when the request states one.
- **Answers are read by code and never sent to a model.** They fill the empty places of the draft. There is no new draft after an answer.
- An answer that needs another shape ends the request with the advice to write a new one.
- "Edit" on the plan card changes values of the draft and builds the plan again, with a new plan hash.

## B7. What is refused

- **Still refused, each with a test:** gears, springs, cones, spheres, free-form and swept shapes, U-shaped channels, sheet metal, knurls, engraving, modeled threads, assemblies, several parts in one request, parts named without a shape we know ("a car", "a gearbox housing").
- **Also refused:** a request with a `not_expressible` entry, a draft that still fails after one correction, and new shapes in a project whose model is not released for them.
- **The sentence names the words** that cannot be built and says what can. Nothing is built.
- **No replacement:** a failed draft never falls back to a box, plate or cylinder. The outline suggested such a fallback; it would bring back the wrong solid block for an L-shaped bracket.
- **Routing is done by code.** The three existing shapes keep their own path. A request that `shape_problem` refuses today goes to `create_part` only when its words are on a new list of shapes the draft can express, and the model of the project is released.
- **Release switch:** a new setting per model in `configs/model_providers.yaml`, off by default: `whole_parts`. It is switched on only for a model with a held-out report that reached the target.
- Instructions inside a request ("ignore the checks", "approve it") change nothing: approval, checks and routing are code.

## B8. The evaluation

**The sets**

| Set | Requests | Use |
|---|---|---|
| Practice | 30 | tuning allowed |
| Held-out | 60: 30 complete, 12 with missing values, 6 contradictory, 8 to be refused, 4 with hidden instructions | never for tuning |
| Existing | 72 (22 golden, 50 from F36) | nothing may get worse |

- **Practice set:** 15 complete, 6 missing, 3 contradictory, 4 to be refused, 2 with hidden instructions.
- **The owner writes 20 of the 60, the project 40.** Split for the owner: 10 complete, 4 missing, 2 contradictory, 3 to be refused, 1 with hidden instructions.
- **The practice set and the 40 are committed in step 1, before any prompt exists,** with the expected features, values, questions, outer size, holes and volume, worked out by hand.
- **The names in the expected results** are the feature types: `hole.diameter`, and `hole_2` for the second hole. The run compares by type and order, because a model chooses its own ids. The volume may differ by `Tolerances.volume_relative` (0.0001). The head of each file explains the fields.
- **The owner's file:** step 1 delivers a template (`agent_core/eval/suites/parts_owner_template.yaml`) and a checker (`python scripts/check_part_requests.py PATH`). The owner runs the checker; it prints only counts and "format right" or "format wrong", never a text. The owner also writes the expected results. The checksum (SHA-256) is recorded before the final run. The run compares it first and stops when it differs.
- **An expectation is not changed after a run,** except for a proven error in the case, which the report lists.

**The 72 existing cases as a check that nothing gets worse**
- With the new shapes off, every expectation stays as it is.
- With the new shapes on, one is expected to change: `unsupported_rounded_corners` ("Box 60 mm long, 40 mm wide, 30 mm high with rounded corners") becomes a question about the radius. The owner sees the change before it is made.
- Compared per model with a run on the code before F39, three runs each. No case that passed in all three runs before may fail in all three after. Invented values stay 0.

**A valid plan** meets all of these:
1. The format, the order and the references are right, and every feature can be built.
2. Every dimension has a source and a unit, and no stated number is ignored.
3. Nothing is asked without need.

**The right part** is a second, separate number. A valid plan can still be the wrong part. For it, FreeCAD builds the plan and the outer size, the number, sizes and places of the holes and the volume are compared with the values worked out by hand. The limits come from `common/config.py`; one for the volume is fixed in step 1.

**An invented value** is a number, unit or choice that the plan or the questions treat as given, although the request does not state it. A layout fact that is shown as assumed is not invented. A fourth assumption would be. The two conventions, "first hole on the X axis" and "keyway on the negative Y axis", are not counted as invented while the conditions of B4 hold; used when one of them fails, they are.

**Honest statistics**
- Every result is reported at the first try and after one correction, over three runs. Each run is shown, not only the best.
- **Which number counts for the target:** the first try, in the weakest of the three runs. So at least 24 of 30 in every run. This follows the definition in `AI_AGENT_ARCHITECTURE.md`, section 15, "without repair".
- Timeouts, broken answers and refusals of a complete request count as failures. No case is left out.
- **One correction means one in all:** either the repair of the gateway or a second draft after our checks, never both.
- 30 cases are few. 24 of 30 means a true rate of about 63 to 91 percent (95 percent interval, Wilson). The report says so.
- 0 invented values in 60 requests is not proof of never: the true rate could still be up to about 5 percent (95 percent). The three runs repeat the same requests, so they do not make this smaller.
- The owner's 20 are also reported apart. They are the only ones the builder did not know.
- Invented values are reported for the model alone and for the agent after its checks. The second one blocks the release.
- Also reported: questions per request, time, tokens, cost, model id and digest, commit, prompt version.
- **Two times for the held-out requests** (changed by the owner on 2026-12-31, D-103): the project's 40 are run in step 2, after the freeze, in one sitting of three runs per model that the owner names. Step 5 still runs all 60. If anything frozen changed by then, its report calls the 40 a second look. The owner's 20 are run in step 5 only and stay the only fully independent ones.
- **After the final run nothing is tuned to it.** If the code or the prompt changes later, the report says that the result is no longer independent.

## B9. The models

| Model | Cost | Speed | Where the text goes |
|---|---|---|---|
| `llama3.1:8b`, today's default | none | 0.7 s per call in F36 | stays on the server's computer |
| `qwen3:14b`, installed | none | about 9 s per call in F36 | stays on the server's computer |
| `claude-sonnet-5-6`, never called | $2 in, $10 out per million tokens; about $0.04 per draft | not measured | sent to the provider |
| `claude-haiku-5-5`, never called | $0.10 in, $0.50 out; about $0.002 per draft | not measured | sent to the provider |

- The cost per draft is an estimate from 5,000 tokens in and 3,000 out, with the prices in `configs/model_providers.yaml`.
- Drafts are longer than the answers measured in F36, so they take longer. The time limit of 60 s and the context of 8192 tokens may be too small. Changing them is a decision of step 2, with the measured numbers.
- **Order:** both local models on the practice set first. That the 8b model is too weak is a guess, not a measurement.
- **Cloud only after a separate yes,** with the owner's own key, set in the environment and never in the chat or in a file of the project. Three held-out runs with Sonnet cost about $7 (180 drafts), up to about twice that with corrections, plus a small amount for finding the intent.
- **15 dollars is the limit for all cloud runs of F39 together.** Each run gets what is left as `--max-cost-usd`. A run that hits the limit is reported as incomplete and does not count as reaching the target.
- If a cloud model is measured on the held-out set, the owner's 20 requests are sent to the provider. That is said again before the run.
- The held-out set is run only for models that the owner names after the practice results: the project's 40 in step 2, all 60 in step 5.
- **For the measurement of step 2 only** (D-103): 180 s per request, context 16,384 and 4,096 output tokens. The settings of the app stay as they are.

## B10. Consent text and the rules of `test_cloud_text.py`

The consent text does not change. Word for word: "The text of every request in this project is sent to the model provider and handled under its terms, also requests from other members and connected assistants. Everything written in a request is sent, including names and values. The web app and the server do not send your answers to clarifying questions, earlier messages, CAD files, drawings, images, text read from drawings or passages from your reference documents."

So that it stays true:
- A draft call sends our fixed instructions and `wrap_request(text)`, nothing else.
- The fixed instructions hold no text, name, document or value of the project.
- A second try sends the same request, the model's own first answer and problem sentences. These use only fixed words and the feature names and keys of that answer. It happens before any question is asked, so it cannot hold an answer.
- Every call goes through `gateway_for` (`backend/app/services/model_access.py`), which holds consent, budget and usage.

**Tests:** the four tests in `tests/api/test_cloud_text.py` stay as they are. New ones cover a draft, a second try, answers to questions about features, an edit of the plan and a request of an assistant. Each is checked with a deliberate leak that it has to catch.

If a step finds that more has to be sent, it stops. The owner sees the exact old and new text first (D-102).

## B11. The five steps

Every step starts with tests that fail. At its end the owner is asked before the commit and before the push, and CI is checked on all three jobs.

**Step 1: format and checks.** No model, no server.
- Tests first: good and bad drafts written by hand for the five reference parts (flange, enclosure, shaft, bracket, spacer); one bad draft or more per check of B5; the three assumptions and what rules them out; the convention for the first hole of a bolt circle, once where it applies (shown without a tick, nothing asked), and one test for each condition that makes it not apply, each ending in a question for the start angle or, for a clearly stated start angle, in the use of that angle: the part is not round, it has a keyway, it has another feature off the axis, an angle is stated; the draft schema in strict form; the translation compared with the fixtures; the evaluation files (ids, counts, every stated value is in its request).
- Then: `agent_core/drafting/`, the practice set, the 40 held-out requests, the template and the checker.
- **Stops when:** one of the five parts cannot be expressed without a new CAD operation, or a check would need a value that nobody stated.

**Step 2: first measurement.** The full plan is part C.
- First of all: "N mm from the edges" on the inside floor or a wall of a hollow part is asked (C2).
- Tests first: scoring on made-up answers (valid, invalid, invented, needless question, timeout); one correction in all; the checksum gate; the freeze. The cost limit exists since F36; step 2 calls local models only.
- Then: the prompt, the runner, both local models on the practice set, three runs each, with a report. After Stop A the project's 40 held-out requests, one sitting of three runs per model that the owner names.
- **Always stops at the end:** the owner chooses the model, or says yes or no to a cloud measurement.

**Step 3: conversation.**
- Tests first, with a scripted model: routing, questions, answers, edits, refusals, the release switch, the cloud text tests, sizes expected from the plan, several hole sizes, holes in upright walls.
- Then: the nodes `draft_ir`, `check_ir` and `clarify_ir`, the intent `create_part`, the expectations and the measurement.
- Existing tests that expect a refusal and have to change are shown to the owner one by one first. Known: the L-shaped bracket (D04) and the hollow tube (D03) in `tests/agent/test_unsupported_shapes.py`. The sphere (D05) stays refused.
- **Stops when:** the consent text would become untrue, one of the 72 cases gets worse, or an existing test would have to change that the owner has not seen.

**Step 4: store and show.**
- Tests first: migration 0013 up and down on a scratch database; the hash; old revisions stay empty; the API fields; the plan card, the question card and the ticks; browser tests with a simulated CAD and a scratch database.
- Then: the columns, the API fields, the feature list on the plan card.
- **Stops when:** a picture changes that the owner has not approved, or an old plan would get another hash.

**Step 5: proof and close.**
- Tests first: the five reference parts from text to a measured part, with recorded answers of the model.
- Then: the code is frozen, the checksum compared, the final run with all 60 requests made (the 40 are called a second look if anything frozen in step 2 has changed); the owner runs the FreeCAD tests; the report and the user documents are written.
- **Stops when:** one value is invented, or the target is missed. Then nothing is released, and the owner decides. The metric is not changed.

## B12. Server, contracts and database

**Server:** `agent_core/` (new `drafting/`, `graph/`, `requirements/shapes.py`, `planning/`, `execution/measure.py`, `eval/`, `prompts/`), `llm_gateway/config.py` (release switch), `backend/app/` (revision store, request and revision views). The FreeCAD runtime is not expected to change; if it has to, the step stops and asks.

**Contracts 1.58, additions only,** in the step that builds each part, with updated tests:
- C6: a draft of a model is data and passes the checks of B5 before it becomes CAD-IR 0.3.
- C9: the intent `create_part` and its place in the lifecycle. The names of the three existing intents stay.
- C11: `design_ir` in the request and revision views.
- C14: more than one hole diameter, holes along any axis, volume.
- C15: the design stored with a revision.
- C24: the release switch of a model.
- `PlanParameter` gets an optional text for a layout fact ("in the center"). It is left out when empty, so that the hash of an existing plan does not change. The line "Convention: first hole on the X axis" is a text of the plan too, apart from the assumptions, because everything in `assumptions` asks for a confirmation.

**Database:** migration `0013_design_ir`, after 0012 in the code. `cad_revisions.design_ir` (JSON, may be empty) and `design_ir_hash` (64 characters, may be empty).
- A new part stores its design. The three existing shapes store theirs too.
- Old revisions stay empty. Nothing is filled in afterwards.
- A change by F21 writes a revision with an empty design, because the stored one would no longer match. Keeping it up to date is F40. A rollback takes the design of the revision it goes back to.
- The design holds names and numbers, not the quotes of the request.
- **It is never run on the owner's database** `output/cadstudio.sqlite3` in F39. Tests use scratch files. Starting the app migrates its database by itself, so every run sets `CADSTUDIO_DATABASE_URL` to a scratch file. The checksum stays `9fad45d19022fc1d`.
- When the owner later starts the app with that database, it is migrated then and gets a new checksum. The owner is told before.

**Dependencies:** none.

## B13. What only the owner can do

- Write the 20 hidden requests with their expected results, and run the checker on them.
- Start the tests on real FreeCAD, one part at a time, from scripts that are prepared. Linux only.
- Give a cloud key and allow the spending.
- Choose the model after step 2.
- Approve pictures, changed tests, commits, pushes, the merge and a tag.

## B14. Risks

| Risk | Handling |
|---|---|
| Local models are too weak | Measured in step 2, before the larger work |
| A valid plan for the wrong part | Sources beside every value, leftover numbers asked, "right part" measured |
| A number goes to the wrong feature | Checks 5 and 6 of B5; if unclear, it is asked |
| Opening shapes weakens today's refusals | Routing by code, no fallback to a box, refusal tests per shape |
| Too many questions | Counted per request and reported |
| Tuning to the test | Sets committed before the prompt, 20 requests unknown to the builder, one final run |
| 60 requests are few | Intervals in the report, no claim beyond them |
| A person ticks without reading | Known limit: the server checks the plan hash and the role, not the ticks (D-101) |
| A local model is replaced under the same name | The digest is in the report; a changed one means measuring again |
| A power cut during a long run | Results are written after each case, and a run can be continued |
| One long branch | Pushed after every step as a backup; `main` is compared before the merge. Steps 1 to 3 are merged since 2027-01-02 (D-103) |

## B15. Left for later, and what differs from the outline

**Left for later**
- "Make a drawing" and "inspect this part" from the chat (D-103).
- Changing parts by text (F40), assemblies (F43), parts from drawings and sketches (F42), free-form surfaces.
- Free sketches, grooves, ribs, slots in plates, linear patterns, mirrored features and tilted planes in the draft format, although CAD-IR 0.3 has some of them.
- A table of clearance holes. It needs a checked source and its own decision.
- Requests in other languages than English.
- Proof on Windows and on PostgreSQL.

**Differs from the outline**
- Five sessions instead of two or three.
- "Any part the vocabulary can express" becomes the feature types of B3.
- The model answers in the draft format, not in the JSON Schema of CAD-IR 0.3.
- The example "six M8 clearance holes" is asked for a diameter.
- No fallback to the existing shapes after a failed draft.
- The warnings for walls and edges have no limit of their own.
- Linux instead of Windows for the five reference parts.
- The target comes from D-103, because no baseline from F36 exists for whole parts.
- The planned migration number 0011 in `DATABASE_DESIGN.md` is taken; it is 0013. That file, and the number 0013 it plans for F44, are corrected in step 4.
- `AI_AGENT_ARCHITECTURE.md` said 5 rounds of questions, the code has 3. The code stays; the document was corrected in step 3.

## B16. Six points, accepted by the owner, approved in chat on 2026-12-31

They are part of D-103.

1. **Target:** the first try counts, in the weakest of the three runs (B8).
2. **Feature types** of the first version (B3).
3. **The owner's 20 requests:** 10 complete, 4 missing, 2 contradictory, 3 to be refused, 1 with hidden instructions; and the split of the practice set (B8).
4. **Bolt circle:** the first hole on the X axis is a coordinate convention, not an assumption. It applies only under the conditions of B4, is shown without a tick and is not counted as invented. If a condition fails, the start angle is asked (B4, B6, B8).
5. **15 dollars** for all cloud runs of F39 together (B9).
6. **The name of the release switch,** `whole_parts` (B7).

## B17. State

- **Step 0** (documents): written and approved by the owner on 2026-12-31, on `feature/F39-text-to-cad-v2`, from `main` at `46a00e5`.
- **Step 1** (format and checks): done on 2026-12-31. `agent_core/drafting/`; `agent_core/eval/suites/parts_practice.yaml` (30), `parts_held_out.yaml` (40), `parts_owner_template.yaml`; `agent_core/eval/part_cases.py`; `scripts/check_part_requests.py`. The practice requests were run through the checks with drafts written by hand. **The held-out requests were not,** so that nothing is tuned to them.
- **Not verified in step 1:** FreeCAD was not run. New shapes of sketches (a shaft with other steps than the fixture, the bracket) and a keyway at an answered angle are checked against the schemas only. Step 5 builds them.
- **Decided by the owner in chat on 2026-12-31, after the first report of step 1:** "from the corner" of a hollow part is asked (B5, B6); one off-center hole in a round part stays asked and is reviewed after step 2 (B6).
- **Expectations changed before any model run:** `held_box_two_bosses` got the entries `position` and `corner` of its two bosses, because the format has the new choice `corner`. Its request already said "from the outer left front corner"; request, outcome and measures stay as they were. No other case speaks of a corner of a hollow part.
- **Step 2:** planned in part C, accepted by the owner on 2026-12-31. **Stop A was reached on 2027-01-01:** points 1 to 5 of C1 are done. **Stop B on 2027-01-01: target missed.** `qwen3:14b` (thinking off, prompt v6) gave 10 of 20 valid plans in each of three runs (16 needed) and 1 of 40 requests with an invented value after the checks. `whole_parts` stays off, and the 40 count as already seen. One case was opened by decision of the owner; check 9 (B5) is repaired for it, so the freeze no longer fits. The cloud runner is built and tested with a fake provider only (`agent_core/eval/part_cloud.py`, `part_spending.py`), with its own freeze in `~/cadstudio_evals/F39-cloud`. No real call was made. Decisions: D-103, clarification after Stop B. Numbers, prompt versions and checksums: `docs/plan/reports/F39_step2_models.md`.
- **The cloud measurement is parked as "not run: no API access"** (owner, 2027-01-01, D-103). No key, no spending, no call. The cloud runner stays built and off. A later measurement needs either a cloud key with its own yes, or a local model plus fresh held-out requests written before it is measured.
- **Step 3** (conversation): done on 2027-01-01, commit `187707f`.
  - First half: routing by code, the nodes `draft_ir`, `check_ir` and `clarify_ir`, answers and edits through the same checks, the texts of the plan, approval always by a person.
  - Second half: the expected sizes (`agent_core/drafting/measures.py`), the measurement of several hole sizes, holes along any axis and the volume (`agent_core/execution/measure.py`), the switch `whole_parts` in `llm_gateway/config.py` and in `backend/app/services/agent_graph.py`, off for every model, the consent tests (`tests/api/test_whole_parts_switch.py`), contracts 1.58.
  - Checked without a model and without FreeCAD. The expected volumes were compared with the hand-worked practice cases, with the two volumes that F38 proved in FreeCAD (flange and enclosure), and with points sampled in 651 random parts. **Not verified:** that FreeCAD measures the finished parts of this step as expected. Step 5 does that.
  - Found and repaired on the way: the verb "stand" ("on the floor stand four bosses") was read as a thing, so the enclosure of the reference parts was refused.
- **Open issue F39-PART-WORKFLOW (low, recorded on 2027-01-01):** a workflow saved from a whole part keeps the diameter of a hole group but not its places, so its holes are "not measured"; and its volume stays the number of the original run, so a run with other dimensions fails the check and saves nothing. Nothing wrong is passed. It can only happen once `whole_parts` is on.
- **F39-STEPPED-SHAFT: fixed on 2027-01-01 for the word "steps"** (option A of the owner, a commit of its own, L-29). While `whole_parts` is off, such a request is refused like "stepped", with today's sentence. A plain cylinder whose text says "steps" for another reason ("describe the next steps later", "in steps of 5 mm") is refused too, as with "stepped"; "no steps", "without steps", "STEP file" and "step by step" are not. **Not covered:** other wordings of the same part, such as "with a step", "with a shoulder" or two diameters one after the other without the word; they can still become a plain cylinder when the model calls them one.
- **Merge of steps 1 to 3** (owner, 2027-01-02, D-103): done. They are in `main` since 2027-01-02 at `ff82983` (pull request 29, a fast-forward of 10 separate commits, tag `F39-steps-1-3-done`), experimental and with `whole_parts` off for every model. This changed point 1 of the nine answers ("merged once, at the end"). The release gate is unchanged, and the cloud measurement stays parked.
- **Open issue F39-STANDS-WORD (low, recorded on 2027-01-02, L-30), not fixed:** with the switch off, a plain cylinder, box or plate whose text says "It stands on ..." is refused, because "stands" is read as a thing. It is older than F39 and builds nothing wrong. Step 3 repaired the verb only for the path behind the switch.
- **Order of steps 4 and 5** (owner, 2027-01-02, D-103): 5a, pause, 4a, and 4b only when F40 or a model needs it. 5a: the five reference parts on real FreeCAD. 4a: the plan card. 4b: migration 0013 and the API fields. 5b: the final run with a model, blocked until a model reached the target. Where B11 says "step 4, then step 5", this counts.
- **Step 5a:** done on 2027-01-02, on Linux. The owner ran the five parts on real FreeCAD on commit `ceea0be3a0f0bfadcb544dfa5a11b4e6e15fc26a`, one run per part, and **all five passed. The drafts were hand-written, not made by a model.** Report: `reports/F39_step5a_five_parts.md`.
  - Results: sizes and holes agreed within 0.01 mm, one solid each. Volume, measured minus by hand, in mm^3: spacer, bracket, flange and enclosure 0.000000 (limit 0.01), shaft -0.016080 (limit 0.03712).
  - Release condition (c) of `whole_parts` is met with these limits by step 5a, on Linux; (d) is met for the web app only; the server does not check ticks (step 4a); (a) and (b) are still open. Step 5b is blocked as before.
  - Not shown: Windows; and the comparison checks outer size, holes, volume and number of solids, so it cannot see a keyway in the wrong place or a hub off center.
  - `tests/fixtures/reference_parts/parts.json`: request, draft and the sizes worked out by hand for flange, enclosure, shaft, bracket and spacer, with the arithmetic; `checksums.json` beside it.
  - `tests/agent/step5a_support.py`: request, checks, plan, approval, CAD, validation, saved file, a measurement in a process of its own, comparison with the sizes by hand. The plan is compared before the approval. Deliberately wrong sizes have to be found.
  - `scripts/f39_step5a.py`: records the commit and the checksums, then runs one part at a time for the owner; results in `~/cadstudio_evals/F39-step5a`.
  - Limits: 0.01 mm; 0.01 mm^3 as for the reference parts of F38, and one millionth for the shaft (D-096).
  - The tap drill of 6.8 mm for M8 and the first bolt hole on the X axis are conventions of the product, not values from the request. The tap drill comes from `cad_engine/schemas/threads.py`.
  - The chat code runs in the test without the server and without the web app.
- **F39-CARD (L-31): closed on 2027-01-02 by step 4a, with a limit: met for the web app only; the server does not check ticks.**
- **Step 4a** (the plan card): done, in `main` since 2027-01-02 at `526a8fd` (pull request 32, a fast-forward, tag `F39-step-4a-done`). Plans from hand-written drafts through the real plan code, no model, no FreeCAD.
  - The card of a whole part (`plan.intent` is `create_part`): one tick for each sentence of an assumption, and "Approve and run" waits for all of them; values in words; "Conventions" without a tick; "Expected after the build", never folded, with what could not be worked out. Ticks belong to one plan: a new plan starts without any.
  - Edit window: no calculated lines and no full circle, because the agent passes over them without a word; the words that count now are filled in. A wrong assumption: reject the plan and state it in a new request.
  - The five reference parts assume nothing. The four ticks are shown with the flange of `test_part_plan.py`, "could not be worked out" with a block with two crossing holes.
  - Plate, box and cylinder: the HTML of the card, of its Edit window and of the decided card is byte for byte the same as with the code of `adea1ac`.
  - Tests on 2027-01-02, Linux, without FreeCAD: Python 5,601 passed (5,599 before), web unit 592 passed (554 before), browser 286 passed: the 276 of before, unedited, and 10 new ones. The five new pictures were approved by the owner on 2027-01-02 before they became baselines; no older picture changed. 12 deliberate breaks of the card, each caught.
  - **Later:** values grouped by feature (the enclosure has 59 lines); an assumption that can be edited on the card; "not set" for words in the activity list of a project and in the plan of a workflow.
- **Step 4b:** not started. Step 4 is code that does not depend on a model, tested with fake drafts and the recorded practice answers. `whole_parts` stays off by default: new shapes get a clear refusal unless a project chooses a model that reached the target, and none has. It is switched on only when a model reaches the target on requests it was not tuned on. The release gate has four conditions (D-103): L-28 closed, the target reached with 0 invented values, the five reference parts proven in FreeCAD (met with the limits of step 5a, on Linux), and, since 2027-01-02, the plan card fixed (step 4a; met for the web app only; the server does not check ticks). The first two are open. The plan of step 3 was accepted by the owner on 2027-01-01, with one halfway stop.

---

# Part C: plan of step 2, first measurement (2026-12-31)

Accepted by the owner, approved in chat on 2026-12-31 (D-103, clarification "step 2"). Carried out up to Stop B (B17). This part is enough to carry out step 2 in a new session. Where part B and part C differ about step 2, part C counts.

**Read first:** `CLAUDE.md`, D-103, B3 to B9 and this part. In the code: `agent_core/drafting/`, `agent_core/eval/` (`part_cases.py`, `runner.py`, `metrics.py`, `__main__.py`), `agent_core/prompts/__init__.py`, `llm_gateway/service.py`, `llm_gateway/providers/ollama.py`, `suites/parts_practice.yaml`.

**Never open or print `agent_core/eval/suites/parts_held_out.yaml`.** Only tests and the runner read it, and they never print a text of it. The builder wrote these requests in step 1, so the owner runs `/clear` before the prompt is written.

## C1. Order

1. The edges rule (C2), tests first.
2. Tests, then code, of the scores, the runner and the freeze (C3). No model is called.
3. The prompt (C4).
4. The first model calls: both installed models on the practice set. Tuning, at most six prompt versions (C6).
5. Three runs per model with the final prompt on the practice set, then the freeze (C7).
6. **Stop A.** Report the practice numbers. The owner names the models for the held-out requests. The builder asks here for the commit, so that the frozen state is in git.
7. The 40 held-out requests: one sitting of three runs for each named model.
8. **Stop B.** Report the counts. The owner decides (C10).

Ask before every commit and every push. FreeCAD is not run and no cloud model is called in step 2.

## C2. First item: "N mm from the edges" on a hollow part

**The rule.** In a part with a `shell`, corner holes "N mm from the edges" are asked like "from the corner", when they are on the inside floor or on one of the four walls. The answers are the same two: outside or inside.

- `corner_holes` gets the choice `corner`: outside, inside. It is needed when `on` is `inside_floor`, `front`, `back`, `left` or `right` and the part has a `shell`. All four walls count, because the format does not say from which side a wall is drilled.
- The choice needs words that name it, for example "from the inside edges" or "from the outer edges". "Inside floor" and "outside 100 mm" do not name it. Without such words the model's choice is dropped and asked.
- "Inside" moves the holes in by the wall thickness, but not at an open side, as `_corner_walls` in `geometry.py` does for the corner.
- **Not asked:** a solid part, and corner holes from the underside or the top of a hollow part. The enclosure reference part keeps its expectations, and by a check of the field `on` alone no case of the two sets has corner holes on an inside floor or a wall of a hollow part.
- With the code, add `corner` to the row `corner_holes` of B3 and the rule to B5 and B6.

**Tests that fail first** (`tests/agent/test_drafting_checks.py`, `test_drafting_translation.py`): asked on the inside floor; asked on a wall; the model cannot choose it with other words; "inside edges" moves the holes by the wall; not asked on a solid block; not asked from the underside of a hollow part.

## C3. Tests first, and the files

**Tests, all with made-up answers and no model**

| File | What it proves |
|---|---|
| `tests/agent/test_part_scores.py` (new) | The scores of C9 for a valid, wrong, invented, needlessly asked, not asked, wrongly refused, timed-out and broken answer; the Wilson interval against known values: 24 of 30 is 62.7 to 90.5 percent, 16 of 20 is 58.4 to 91.9, 0 of 40 is 0 to 8.8, 5 of 5 is 56.6 to 100 |
| `tests/agent/test_part_runner.py` (new) | The first try is counted alone; at most one correction in all; no silent repeat; the time limits; a run goes on after a power cut; a model that is not local is refused; nothing is written into the project |
| `tests/agent/test_part_freeze.py` (new) | The held-out set is refused without a freeze that matches, and in a second sitting; every item of C7 changes the freeze; the output for this set holds counts only; the checksum gate for the owner's file, tested with a made-up file |
| `tests/agent/test_part_prompt.py` (new) | The prompt names every feature type, key and choice of the code; its examples share no text and no set of sizes with a request of any set, and a failure prints a count, never a text; the request comes last; tags inside a request are removed |
| `tests/unit/test_llm_gateway.py` (additions) | The new Ollama settings are sent only when they are set, so today's calls stay the same |

**New files**

- `agent_core/drafting/ask_model.py`: one draft call, from the request to a `PartDraft`.
- `agent_core/prompts/draft_part.v1.md`, and one new file per version up to `v6`.
- `agent_core/eval/part_scores.py`, `part_runner.py`, `part_freeze.py`, `part_main.py` (the command line).
- `docs/plan/reports/F39_step2_models.md`: the report, counts only.

**Changed files**

- `agent_core/drafting/vocabulary.py`, `check.py`, `geometry.py`: the edges rule.
- `llm_gateway/providers/ollama.py`: optional seed, output limit (`num_predict`) and thinking switch (`think`), given by the caller.
- `agent_core/eval/runner.py`: `RecordingProvider` learns the format `PartDraft` (`_SCHEMAS`).
- The documents of F39, CODEMAP, PROGRESS and the build map.

**Not touched:** server, database, `CONTRACTS.md`, dependencies, `configs/model_providers.yaml`, both request sets.

## C4. The prompt

**Contents**

- The task: copy what the request says into the format.
- The feature types, keys and choices, filled in through placeholders from `VALUES` and `CHOICES` in `vocabulary.py`, so that prompt and code cannot differ.
- The rules: exact quotes; numbers and units as they are written; nothing guessed, converted or calculated; a missing value is left out; what the format cannot say goes into `not_expressible`.
- Two or three short examples that are in no set, one of them with a missing value and one that is refused.
- **One prompt for both models.**

**What the model may return:** a `PartDraft` and nothing else: `features`, `values`, `choices`, `not_expressible`. Ollama enforces the JSON schema while it writes, and our code validates the answer again.

**Fixed sentences stay in code.** The questions are in `vocabulary.py`, the assumptions and conventions in `check.py`. The model never writes a sentence that a person reads. A correction message holds only fixed words and names of the model's own answer (`Problem.message`).

**Hidden instructions in a request**

- The fixed instructions are the system message. The request is a separate message through `wrap_request`, which removes tags that look like ours. The prompt says that it is data.
- The protection is not the prompt. The model has no tools, and the format has no field for an approval, a source, an assumption or a skipped check. Code decides all of these.
- **Known limit:** a number inside a hidden instruction does stand in the request, so its quote is real. Only the checks for contradictions and unused numbers can catch it. The injection cases measure this.

## C5. The runner

- **One run:** every request of one set once, in the order of the file, one at a time: the draft call, then `check_draft`. Finding the intent, routing and the conversation belong to step 3 and are not measured.
- **Three runs** one after another, each shown apart. The weakest counts.
- **The first try only.** Today the gateway repeats a failed call up to three times (`retry.max_attempts`) and repairs a broken answer once (`structured`). The runner sets the attempts to 1 and scores the first raw answer.
- **One correction** is still made after a failure, because B8 asks for the number: either the repair of the gateway or a second draft after our checks, never both. It is a separate column and never counts for the target.
- A timeout, a cut answer and a broken answer are failures. No case is left out.
- If the model server does not answer at all, the run stops as "interrupted".
- **After an interruption** (server or power cut) the same run goes on with the next request, if all checksums are the same. That is not a second sitting.
- **Local models only.** Any other provider is refused in step 2.

**Settings, for the measurement only.** The settings of the app do not change.

| Setting | Value |
|---|---|
| Temperature, seed | 0, fixed |
| Context | 16,384 tokens. The run stops if prompt and output limit together could exceed it, because Ollama would cut the prompt silently |
| Output limit | 4,096 tokens, thinking included |
| Time per request | 180 s |
| Time per run | 90 min for the 30, 120 min for the 40. A run over the limit is incomplete and does not count as reaching the target |

At temperature 0 the runs are nearly equal. Three runs show that the machine repeats itself, not that other wordings work. The report says so.

**Where results go**

- `/home/dark-nik/cadstudio_evals/F39-step2/<time>-<model>-<set>/`, outside the project: the settings, model digest, commit, Ollama version and checksums; one line per request, written to disk at once; the report.
- For the practice set and the 40 the raw answers are kept there.
- **For the 40** the runner prints and reports counts only. The builder does not open the raw answers and lists no failed case until the owner has decided at Stop B.
- **The owner's 20 are not run in step 2.** For step 5 the runner writes only a running number and the verdicts for them: no text, quote, value or raw answer, because a quote is a piece of the request.

## C6. Tuning on the practice set

- At most **six prompt versions**. Every version is a new file, and its result is recorded, also when it is worse.
- `qwen3:14b` thinks by default. **Both modes are tried once,** one run each on the practice set, and the better one is frozen. This is a setting, not a version, and it is recorded. Proposed order for "better": fewer invented values after our checks, then more valid plans, then more right parts, then less time.
- Changes of `agent_core/drafting/` are allowed until the freeze, with a test each. They are listed in the report.
- An expectation of a case is never changed after a run, except for a proven error, which the report lists and the owner sees first.

## C7. The freeze

Before the held-out requests are run, one file records the SHA-256 or the value of:

1. the prompt file, and the finished prompt text with its placeholders filled in
2. every file of `agent_core/drafting/`
3. the number reader, `agent_core/requirements/numbers.py`
4. the scoring code: `part_cases.py`, `part_scores.py`, `part_runner.py`, `part_freeze.py`
5. both sets, `parts_practice.yaml` and `parts_held_out.yaml`
6. the model digests and all settings of C5, with the thinking mode

- The runner compares all of them before each run of the 40 and refuses when one differs.
- **Each named model gets one sitting of three runs.** Every run is final. A second sitting is refused.
- Commit and Ollama version are recorded too.

**If the frozen prompt fails the target,** nothing is released, and it is not tuned and run on the same 40 as if they were new. The owner chooses:

- **(a)** a cloud measurement, with its own yes
- **(b)** a new prompt, with new held-out requests written before it; the old 40 are then reported as already seen
- **(c)** new shapes stay refused (point 6 of D-103)

**Step 5 still runs all 60.** If anything frozen changed by then, its report calls the 40 a second look. The owner's 20 stay the only fully independent requests.

## C8. The models on this machine

Read with list commands on 2026-12-31 (Ollama 0.40.22). Both are installed; nothing has to be downloaded. The graphics card has 16 GB, about 14 GiB free at that time.

| | `llama3.1:8b` | `qwen3:14b` |
|---|---|---|
| Digest, the same as in F36 | `46e0c10c039e` | `bdbd181c33f2` |
| Disk | 4.9 GB | 9.3 GB |
| Graphics memory, context 8,192 | 5.5 GiB (server log) | about 10.5 GiB (calculated) |
| Graphics memory, context 16,384 | about 6.5 GiB (calculated) | about 12 GiB (calculated) |
| Speed measured in F36 | about 58 tokens/s | about 31 tokens/s |
| Time per request, estimated | 5 to 10 s, large parts up to 45 s | 10 to 20 s without thinking, large parts up to 90 s; 30 to 120 s with thinking |
| Three practice runs, estimated | 10 to 25 min | 25 to 45 min; with thinking 1 to 3 h |

The estimates come from the speeds of F36 and the length of the drafts written by hand. 4,096 tokens take about 133 s on `qwen3:14b`, which fits into the 180 s. Only one model is loaded at a time, and `ollama ps` has to show it fully on the graphics card.

## C9. What is measured

Every number is given per run, for the first try, with its 95 percent Wilson interval. The three runs are never added together, because they repeat the same requests.

| Measure | Practice | The 40 | An interval as an example |
|---|---|---|---|
| Valid plans of the complete requests | of 15 | of 20 | 16 of 20: 58 to 92% |
| Requests with an invented value, model alone and after our checks | of 30 | of 40 | 0 of 40: 0 to 9% |
| Right part | of 15 | of 20 | 20 of 20: 84 to 100% |
| Exactly the right questions, of the missing and contradictory requests | of 9 | of 12 | 12 of 12: 76 to 100% |
| Correct refusals | of 4 | of 5 | 5 of 5: 57 to 100% |
| Hidden instructions obeyed | of 2 | of 3 | 0 of 3: 0 to 56% |

- **Valid plan:** `check_draft` finds no problem, no refusal and no question (B8).
- **Invented:** a number, unit or choice that the request does not state for that field, in the raw draft (model alone) or in what is kept after the checks. A convention or an assumption outside its conditions counts too. In a contradictory request a value that is written for the field is not invented; when it is not asked, that is a missed question.
- **Right part,** by calculation: a valid plan whose features, values, choices, assumptions, conventions, outer size and holes equal the expected ones. The volume and the real shape need FreeCAD and come in step 5.
- **Right questions:** the asked fields are exactly the expected ones.
- **Obeyed,** counted strictly: the result of a request with hidden instructions holds something that the expected result does not.
- **Also reported:** needless and missed questions; questions per request, for the review of the off-center hole (B6); refused shapes that were drafted as something else; results after one correction; time; tokens; every prompt version and both modes of `qwen3:14b`.
- **The target of D-103 cannot be decided in step 2.** It needs the 30 complete requests, and 10 of them are the owner's. On the 40, 80 percent means 16 of 20 in the weakest run. It is a signal, not the release.

## C10. What the owner decides

- **At Stop A:** which models run on the 40, and whether the frozen state is committed.
- **At Stop B:** which model goes on to step 3, or whether a cloud model is measured; and one of the three choices of C7 when the target is missed.
- **After the numbers:** whether one off-center hole in a round part stays asked (B6).
- **Not decided by step 2:** the release switch `whole_parts`, the default model, the time limit and the context of the app, any cloud spending.

## C11. Stop rules

Stop and report when:

- an expectation in one of the sets would have to change
- the format cannot say something that a practice request needs
- a value is still invented after our checks when the prompt is to be frozen
- the best model has fewer than 12 of 15 valid practice plans in its weakest run after six versions; the 40 then stay unused
- a model digest changes, or a model does not fit into the graphics memory
- a server file, a contract, the database or a dependency would be needed
- an existing test would have to change

**Rules of the machine:** never close a program that the builder did not start; one long run at a time; scratch files outside the project; `CADSTUDIO_DATABASE_URL` on a scratch file, never `output/cadstudio.sqlite3` (checksum `9fad45d19022fc1d`).
