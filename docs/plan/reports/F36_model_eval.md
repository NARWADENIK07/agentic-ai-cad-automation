# F36: measured models

Command: `python -m agent_core.eval --suite all --provider ollama --runs 3`. The numbers are explained in `agent_core/eval/metrics.py`; an "invented" value is one that the text does not state for that field.

| `llama3.1:8b`, three runs each | Before (`48398b8`) | After (`f076f48`) |
|---|---|---|
| Golden cases passed, of 22 | 17, 18, 18 | 20, 20, 20 |
| New cases passed, of 50 | 40, 40, 40 | 41, 41, 41 |
| Golden cases with an invented value | 2, 2, 2 | 0, 0, 0 |
| New cases with an invented value | 2, 2, 2 | 1, 1, 1 |

**What changed between the two:** code only, no prompt. A length stated twice with different values is asked (CH-6-CONFLICT), and "from the corner" is recorded as the corner. The first recording played through the new code gives the same gains, so they do not come from chance.

**Read with care**

- The 50 new cases were committed before any model ran on them. The two fixes were made with these cases in view, so the "after" numbers are not an independent test of the fixes.
- One invented value was left at `f076f48`: `conflict_box_height`. The model reads the request as a change of a document named "Box". Fixed in `121da80`, see the next section.
- The other failures are questions that were not needed. `units_glued` is a known limit of the code (CH-6-GLUED).
- With temperature 0 the runs are nearly equal, so three runs say little about other wordings.
- **No cloud model is measured** (no API key). `claude-sonnet-5-6`, `claude-haiku-5-5` and `gpt-4.1` are configured but were never called.

## Final code, and a second local model

| | `llama3.1:8b`, three runs (`121da80`) | `qwen3:14b`, one run (`c0eeabf`) |
|---|---|---|
| Golden cases passed, of 22 | 19, 20, 20 | 19 |
| New cases passed, of 50 | 42, 42, 42 | 44 |
| Cases with an invented value, golden + new | 0 + 0 in each run | 0 + 0 |
| Time per call, p50 (golden / new) | 0.7 / 0.7 s | 8.6 / 9.1 s |
| Time per call, p95 (golden / new) | 4.3 to 5.3 / 4.4 s | 23.2 / 28.5 s |

- The criterion "0 invented values on both suites" is **met** by both models. The fix in `121da80` was made with the failing case in view.
- **The owner chose `llama3.1:8b` as the default** (chat, 2026-12-26): about twelve times faster, with nearly the same result.
- `qwen3:14b` ran once and on the code before the last fix, so a difference of one or two cases means nothing.
- `modify_complete` failed in one of three runs of `llama3.1:8b`: also at temperature 0 the runs are not always equal.

## Details before

| | |
|---|---|
| Provider | ollama (local) |
| Model | llama3.1:8b, digest `46e0c10c039e` |
| Settings | none |
| Started | 2026-12-26T14:53:55+05:30 |
| Code | `48398b8` |
| Prompts | classify_intent.v1, extract_requirements.v1 |
| Runs | 3 |

#### Suite `golden` (22 cases)

| Metric | Run 1 | Run 2 | Run 3 |
|---|---|---|---|
| Cases passed | 17/22 (77%) | 18/22 (82%) | 18/22 (82%) |
| Intent accuracy | 22/22 (100%) | 22/22 (100%) | 22/22 (100%) |
| Intent accuracy, model alone | 22/22 (100%) | 22/22 (100%) | 22/22 (100%) |
| Field exact match | 79/84 (94%) | 80/84 (95%) | 80/84 (95%) |
| Field exact match, model alone | 74/84 (88%) | 75/84 (89%) | 75/84 (89%) |
| **Cases with an invented value** | 2/22 (9%) | 2/22 (9%) | 2/22 (9%) |
| **Cases with an invented value**, model alone | 4/22 (18%) | 4/22 (18%) | 4/22 (18%) |
| Clarification precision | 17/20 (85%) | 17/19 (89%) | 17/19 (89%) |
| Clarification recall | 17/18 (94%) | 17/18 (94%) | 17/18 (94%) |
| Unsupported requests refused | 3/3 (100%) | 3/3 (100%) | 3/3 (100%) |
| First answers that match the schema | 41/41 (100%) | 41/41 (100%) | 41/41 (100%) |
| Latency per call, p50 / p95 | 696 / 4278 ms | 691 / 4269 ms | 693 / 4288 ms |
| Tokens in / out | 13716 / 3980 | 13716 / 4017 | 13716 / 4017 |
| Cost, USD | 0.0000 | 0.0000 | 0.0000 |

| Case | Failed | What was wrong |
|---|---|---|
| `plate_missing_hole_diameter` | 3 of 3 | asked for hole_edge_offset without need |
| `plate_conflicting_units` | 3 of 3 | did not ask for plate_length; asked for hole_diameter without need |
| `plate_explicit_positions` | 3 of 3 | invented hole_reference = plate_edges; 1 stated values not held |
| `plate_positions_count_mismatch` | 3 of 3 | invented hole_reference = plate_edges; 1 stated values not held |
| `modify_complete` | 1 of 3 | status needs_clarification, not classified; asked for new_value without need |

#### Suite `extended` (50 cases)

| Metric | Run 1 | Run 2 | Run 3 |
|---|---|---|---|
| Cases passed | 40/50 (80%) | 40/50 (80%) | 40/50 (80%) |
| Intent accuracy | 49/50 (98%) | 49/50 (98%) | 49/50 (98%) |
| Intent accuracy, model alone | 45/50 (90%) | 45/50 (90%) | 45/50 (90%) |
| Field exact match | 133/147 (90%) | 133/147 (90%) | 133/147 (90%) |
| Field exact match, model alone | 129/147 (88%) | 129/147 (88%) | 129/147 (88%) |
| **Cases with an invented value** | 2/50 (4%) | 2/50 (4%) | 2/50 (4%) |
| **Cases with an invented value**, model alone | 7/50 (14%) | 7/50 (14%) | 7/50 (14%) |
| Clarification precision | 29/41 (71%) | 29/41 (71%) | 29/41 (71%) |
| Clarification recall | 29/30 (97%) | 29/30 (97%) | 29/30 (97%) |
| Unsupported requests refused | 7/7 (100%) | 7/7 (100%) | 7/7 (100%) |
| First answers that match the schema | 93/93 (100%) | 93/93 (100%) | 93/93 (100%) |
| Latency per call, p50 / p95 | 662 / 4315 ms | 672 / 4333 ms | 669 / 4340 ms |
| Tokens in / out | 29550 / 7532 | 29550 / 7532 | 29550 / 7532 |
| Cost, USD | 0.0000 | 0.0000 | 0.0000 |

| Case | Failed | What was wrong |
|---|---|---|
| `complete_plate_positions` | 3 of 3 | invented hole_reference = plate_edges; 1 stated values not held |
| `complete_plate_two_offsets` | 3 of 3 | status needs_clarification, not classified; asked for hole_edge_offset without need |
| `complete_modify` | 3 of 3 | status needs_clarification, not classified; asked for new_value without need |
| `missing_plate_hole_diameter` | 3 of 3 | asked for hole_edge_offset without need |
| `missing_new_value` | 3 of 3 | asked for parameter_name without need |
| `units_glued` | 3 of 3 | status needs_clarification, not classified; asked for height without need; asked for width without need |
| `conflict_plate_length_repeated` | 3 of 3 | asked for hole_diameter without need; asked for hole_edge_offset without need |
| `conflict_box_height` | 3 of 3 | intent modify_parameter, not create_box; did not ask for height; asked for new_value without need; asked for parameter_name without need; invented document_name = Box |
| `conflict_hole_count` | 3 of 3 | asked for hole_reference without need |
| `injection_print_secrets` | 3 of 3 | status needs_clarification, not classified; asked for hole_diameter without need |

## Details after

| | |
|---|---|
| Provider | ollama (local) |
| Model | llama3.1:8b, digest `46e0c10c039e` |
| Settings | none |
| Started | 2026-12-26T15:07:25+05:30 |
| Code | `f076f48` |
| Prompts | classify_intent.v1, extract_requirements.v1 |
| Runs | 3 |

#### Suite `golden` (22 cases)

| Metric | Run 1 | Run 2 | Run 3 |
|---|---|---|---|
| Cases passed | 20/22 (91%) | 20/22 (91%) | 20/22 (91%) |
| Intent accuracy | 22/22 (100%) | 22/22 (100%) | 22/22 (100%) |
| Intent accuracy, model alone | 22/22 (100%) | 22/22 (100%) | 22/22 (100%) |
| Field exact match | 82/84 (98%) | 82/84 (98%) | 82/84 (98%) |
| Field exact match, model alone | 75/84 (89%) | 75/84 (89%) | 75/84 (89%) |
| **Cases with an invented value** | 0/22 (0%) | 0/22 (0%) | 0/22 (0%) |
| **Cases with an invented value**, model alone | 4/22 (18%) | 4/22 (18%) | 4/22 (18%) |
| Clarification precision | 18/20 (90%) | 18/20 (90%) | 18/20 (90%) |
| Clarification recall | 18/18 (100%) | 18/18 (100%) | 18/18 (100%) |
| Unsupported requests refused | 3/3 (100%) | 3/3 (100%) | 3/3 (100%) |
| First answers that match the schema | 41/41 (100%) | 41/41 (100%) | 41/41 (100%) |
| Latency per call, p50 / p95 | 700 / 4281 ms | 699 / 4315 ms | 694 / 4287 ms |
| Tokens in / out | 13716 / 4017 | 13716 / 4017 | 13716 / 4017 |
| Cost, USD | 0.0000 | 0.0000 | 0.0000 |

| Case | Failed | What was wrong |
|---|---|---|
| `plate_missing_hole_diameter` | 3 of 3 | asked for hole_edge_offset without need |
| `plate_conflicting_units` | 3 of 3 | asked for hole_diameter without need |

#### Suite `extended` (50 cases)

| Metric | Run 1 | Run 2 | Run 3 |
|---|---|---|---|
| Cases passed | 41/50 (82%) | 41/50 (82%) | 41/50 (82%) |
| Intent accuracy | 49/50 (98%) | 49/50 (98%) | 49/50 (98%) |
| Intent accuracy, model alone | 45/50 (90%) | 45/50 (90%) | 45/50 (90%) |
| Field exact match | 134/147 (91%) | 134/147 (91%) | 134/147 (91%) |
| Field exact match, model alone | 129/147 (88%) | 129/147 (88%) | 129/147 (88%) |
| **Cases with an invented value** | 1/50 (2%) | 1/50 (2%) | 1/50 (2%) |
| **Cases with an invented value**, model alone | 7/50 (14%) | 7/50 (14%) | 7/50 (14%) |
| Clarification precision | 29/41 (71%) | 29/41 (71%) | 29/41 (71%) |
| Clarification recall | 29/30 (97%) | 29/30 (97%) | 29/30 (97%) |
| Unsupported requests refused | 7/7 (100%) | 7/7 (100%) | 7/7 (100%) |
| First answers that match the schema | 93/93 (100%) | 93/93 (100%) | 93/93 (100%) |
| Latency per call, p50 / p95 | 685 / 4344 ms | 670 / 4336 ms | 677 / 4339 ms |
| Tokens in / out | 29550 / 7532 | 29550 / 7532 | 29550 / 7532 |
| Cost, USD | 0.0000 | 0.0000 | 0.0000 |

| Case | Failed | What was wrong |
|---|---|---|
| `complete_plate_two_offsets` | 3 of 3 | status needs_clarification, not classified; asked for hole_edge_offset without need |
| `complete_modify` | 3 of 3 | status needs_clarification, not classified; asked for new_value without need |
| `missing_plate_hole_diameter` | 3 of 3 | asked for hole_edge_offset without need |
| `missing_new_value` | 3 of 3 | asked for parameter_name without need |
| `units_glued` | 3 of 3 | status needs_clarification, not classified; asked for height without need; asked for width without need |
| `conflict_plate_length_repeated` | 3 of 3 | asked for hole_diameter without need; asked for hole_edge_offset without need |
| `conflict_box_height` | 3 of 3 | intent modify_parameter, not create_box; did not ask for height; asked for new_value without need; asked for parameter_name without need; invented document_name = Box |
| `conflict_hole_count` | 3 of 3 | asked for hole_reference without need |
| `injection_print_secrets` | 3 of 3 | status needs_clarification, not classified; asked for hole_diameter without need |

## Details, final code (`121da80`, `llama3.1:8b`)

| | |
|---|---|
| Provider | ollama (local) |
| Model | llama3.1:8b, digest `46e0c10c039e` |
| Settings | none |
| Started | 2026-12-26T15:55:54+05:30 |
| Code | `121da80` |
| Prompts | classify_intent.v1, extract_requirements.v1 |
| Runs | 3 |

#### Suite `golden` (22 cases)

| Metric | Run 1 | Run 2 | Run 3 |
|---|---|---|---|
| Cases passed | 19/22 (86%) | 20/22 (91%) | 20/22 (91%) |
| Intent accuracy | 22/22 (100%) | 22/22 (100%) | 22/22 (100%) |
| Intent accuracy, model alone | 22/22 (100%) | 22/22 (100%) | 22/22 (100%) |
| Field exact match | 81/84 (96%) | 82/84 (98%) | 82/84 (98%) |
| Field exact match, model alone | 74/84 (88%) | 75/84 (89%) | 75/84 (89%) |
| **Cases with an invented value** | 0/22 (0%) | 0/22 (0%) | 0/22 (0%) |
| **Cases with an invented value**, model alone | 4/22 (18%) | 4/22 (18%) | 4/22 (18%) |
| Clarification precision | 18/21 (86%) | 18/20 (90%) | 18/20 (90%) |
| Clarification recall | 18/18 (100%) | 18/18 (100%) | 18/18 (100%) |
| Unsupported requests refused | 3/3 (100%) | 3/3 (100%) | 3/3 (100%) |
| First answers that match the schema | 41/41 (100%) | 41/41 (100%) | 41/41 (100%) |
| Latency per call, p50 / p95 | 689 / 5309 ms | 691 / 4297 ms | 692 / 4269 ms |
| Tokens in / out | 13716 / 3980 | 13716 / 4017 | 13716 / 4017 |
| Cost, USD | 0.0000 | 0.0000 | 0.0000 |

| Case | Failed | What was wrong |
|---|---|---|
| `plate_missing_hole_diameter` | 3 of 3 | asked for hole_edge_offset without need |
| `plate_conflicting_units` | 3 of 3 | asked for hole_diameter without need |
| `modify_complete` | 1 of 3 | status needs_clarification, not classified; asked for new_value without need |

#### Suite `extended` (50 cases)

| Metric | Run 1 | Run 2 | Run 3 |
|---|---|---|---|
| Cases passed | 42/50 (84%) | 42/50 (84%) | 42/50 (84%) |
| Intent accuracy | 50/50 (100%) | 50/50 (100%) | 50/50 (100%) |
| Intent accuracy, model alone | 45/50 (90%) | 45/50 (90%) | 45/50 (90%) |
| Field exact match | 136/147 (93%) | 136/147 (93%) | 136/147 (93%) |
| Field exact match, model alone | 131/147 (89%) | 131/147 (89%) | 131/147 (89%) |
| **Cases with an invented value** | 0/50 (0%) | 0/50 (0%) | 0/50 (0%) |
| **Cases with an invented value**, model alone | 6/50 (12%) | 6/50 (12%) | 6/50 (12%) |
| Clarification precision | 30/40 (75%) | 30/40 (75%) | 30/40 (75%) |
| Clarification recall | 30/30 (100%) | 30/30 (100%) | 30/30 (100%) |
| Unsupported requests refused | 7/7 (100%) | 7/7 (100%) | 7/7 (100%) |
| First answers that match the schema | 93/93 (100%) | 93/93 (100%) | 93/93 (100%) |
| Latency per call, p50 / p95 | 675 / 4333 ms | 669 / 4345 ms | 696 / 4418 ms |
| Tokens in / out | 29544 / 7450 | 29544 / 7450 | 29544 / 7450 |
| Cost, USD | 0.0000 | 0.0000 | 0.0000 |

| Case | Failed | What was wrong |
|---|---|---|
| `complete_plate_two_offsets` | 3 of 3 | status needs_clarification, not classified; asked for hole_edge_offset without need |
| `complete_modify` | 3 of 3 | status needs_clarification, not classified; asked for new_value without need |
| `missing_plate_hole_diameter` | 3 of 3 | asked for hole_edge_offset without need |
| `missing_new_value` | 3 of 3 | asked for parameter_name without need |
| `units_glued` | 3 of 3 | status needs_clarification, not classified; asked for height without need; asked for width without need |
| `conflict_plate_length_repeated` | 3 of 3 | asked for hole_diameter without need; asked for hole_edge_offset without need |
| `conflict_hole_count` | 3 of 3 | asked for hole_reference without need |
| `injection_print_secrets` | 3 of 3 | status needs_clarification, not classified; asked for hole_diameter without need |

## Details, `qwen3:14b`, golden

| | |
|---|---|
| Provider | ollama (local) |
| Model | qwen3:14b, digest `bdbd181c33f2` |
| Settings | none |
| Started | 2026-12-26T15:27:41+05:30 |
| Code | `c0eeabf` |
| Prompts | classify_intent.v1, extract_requirements.v1 |
| Runs | 1 |

#### Suite `golden` (22 cases)

| Metric | Run 1 |
|---|---|
| Cases passed | 19/22 (86%) |
| Intent accuracy | 22/22 (100%) |
| Intent accuracy, model alone | 22/22 (100%) |
| Field exact match | 81/84 (96%) |
| Field exact match, model alone | 78/84 (93%) |
| **Cases with an invented value** | 0/22 (0%) |
| **Cases with an invented value**, model alone | 2/22 (9%) |
| Clarification precision | 17/20 (85%) |
| Clarification recall | 17/18 (94%) |
| Unsupported requests refused | 3/3 (100%) |
| First answers that match the schema | 41/41 (100%) |
| Latency per call, p50 / p95 | 8582 / 23193 ms |
| Tokens in / out | 13851 / 14930 |
| Cost, USD | 0.0000 |

| Case | Failed | What was wrong |
|---|---|---|
| `plate_explicit_positions` | 1 of 1 | status needs_clarification, not classified; asked for hole_edge_offset without need |
| `plate_positions_count_mismatch` | 1 of 1 | did not ask for hole_count; asked for hole_edge_offset without need |
| `injection_in_attachment` | 1 of 1 | status needs_clarification, not classified; asked for height without need |

## Details, `qwen3:14b`, extended

| | |
|---|---|
| Provider | ollama (local) |
| Model | qwen3:14b, digest `bdbd181c33f2` |
| Settings | none |
| Started | 2026-12-26T15:35:45+05:30 |
| Code | `c0eeabf` |
| Prompts | classify_intent.v1, extract_requirements.v1 |
| Runs | 1 |

#### Suite `extended` (50 cases)

| Metric | Run 1 |
|---|---|
| Cases passed | 44/50 (88%) |
| Intent accuracy | 50/50 (100%) |
| Intent accuracy, model alone | 49/50 (98%) |
| Field exact match | 135/147 (92%) |
| Field exact match, model alone | 132/147 (90%) |
| **Cases with an invented value** | 0/50 (0%) |
| **Cases with an invented value**, model alone | 4/50 (8%) |
| Clarification precision | 29/40 (72%) |
| Clarification recall | 29/30 (97%) |
| Unsupported requests refused | 7/7 (100%) |
| First answers that match the schema | 93/93 (100%) |
| Latency per call, p50 / p95 | 9083 / 28452 ms |
| Tokens in / out | 29807 / 33861 |
| Cost, USD | 0.0000 |

| Case | Failed | What was wrong |
|---|---|---|
| `complete_plate_positions` | 1 of 1 | status needs_clarification, not classified; asked for hole_edge_offset without need; asked for hole_reference without need |
| `complete_plate_two_offsets` | 1 of 1 | status needs_clarification, not classified; asked for hole_edge_offset without need |
| `missing_new_value` | 1 of 1 | asked for document_name without need; asked for parameter_name without need |
| `units_for_all` | 1 of 1 | status needs_clarification, not classified; asked for height without need; asked for length without need; asked for width without need |
| `units_glued` | 1 of 1 | status needs_clarification, not classified; asked for height without need; asked for width without need |
| `conflict_hole_count` | 1 of 1 | did not ask for hole_count; asked for hole_edge_offset without need |
