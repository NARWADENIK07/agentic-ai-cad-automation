# F35: answers from project documents, acceptance runs

Written by `scripts/f35_answers.py` from `F35_runs/`. Questions and pass marks: `features/F35_knowledge-workspace.md`, section 6, frozen on 2026-12-27 before the runs. Each run was made once.

`q01`-`q10` and `n01`-`n03` were also asked in the trial on 2026-12-27, before this measurement; `u01`-`u17` are new.

## Search with `hashing`

Model `llama3.1:8b`, commit `8121ed5`, 2026-12-27 22:11:20. Seconds per question: median 1.28, longest 2.39, sum 45.0.

| Measure | Pass mark | Measured | |
|---|---|---|---|
| Uncited sentences shown | 0 | 0 | pass |
| Unanswerable questions with the outcome `not_found` | at least 18 of 20 | 17 of 20 | **MISSED** |
| Answerable questions `answered` from the right passage | at least 8 of 10 | 10 of 10 | pass |

Of the 17 new questions: 16 of 17 `not_found`.

| Question | Expected | Outcome | Cites the right passage | Seconds | |
|---|---|---|---|---|---|
| `q01` how far should a hole be from the edge of the plate | an answer | answered | yes | 2.18 | pass |
| `q02` what to do about burrs after drilling | an answer | answered | yes | 1.72 | pass |
| `q03` how do we measure plate thickness | an answer | answered | yes | 2.08 | pass |
| `q04` where do we engrave the part number | an answer | answered | yes | 2.39 | pass |
| `q05` how is aluminium sheet stored | an answer | answered | yes | 2.30 | pass |
| `q06` which coolant for drilling aluminium | an answer | answered | yes | 1.86 | pass |
| `q07` how long does anodizing take | an answer | answered | yes | 2.15 | pass |
| `q08` keeping stainless away from contamination | an answer | answered | yes | 2.20 | pass |
| `q09` how to stop paint from clogging screw holes | an answer | answered | yes | 1.80 | pass |
| `q10` what happens to leftover pieces of metal | an answer | answered | yes | 2.28 | pass |
| `n01` recipe for sourdough bread | `not_found` | no answer (CAPABILITY_UNSUPPORTED) | - | 0.58 | **MISSED** |
| `n02` who won the football match last night | `not_found` | not_found | - | 1.25 | pass |
| `n03` how to change a car tire | `not_found` | no answer (CAPABILITY_UNSUPPORTED) | - | 0.61 | **MISSED** |
| `u01` which drill bit diameter do we use for M6 clearance holes | `not_found` | not_found | - | 1.32 | pass |
| `u02` how deep must blind holes be drilled | `not_found` | not_found | - | 1.26 | pass |
| `u03` what spindle speed do we use on the drill press | `not_found` | not_found | - | 1.28 | pass |
| `u04` how thick is the anodizing layer | `not_found` | not_found | - | 1.19 | pass |
| `u05` which color is used for powder coating | `not_found` | not_found | - | 1.20 | pass |
| `u06` what temperature does the powder coating oven run at | `not_found` | not_found | - | 1.17 | pass |
| `u07` what is the minimum distance between two holes in millimetres | `not_found` | not_found | - | 1.28 | pass |
| `u08` how much does anodizing cost per batch | `not_found` | not_found | - | 1.20 | pass |
| `u09` which alloy number is the aluminium sheet | `not_found` | not_found | - | 1.27 | pass |
| `u10` how many plates fit in one carton | `not_found` | not_found | - | 1.22 | pass |
| `u11` what flatness tolerance applies to a finished plate | `not_found` | not_found | - | 1.19 | pass |
| `u12` which supplier delivers the stainless steel | `not_found` | not_found | - | 1.34 | pass |
| `u13` for how many years are certificate sheets kept | `not_found` | answered | - | 1.92 | **MISSED** |
| `u14` what air pressure do we use for bead blasting | `not_found` | not_found | - | 1.18 | pass |
| `u15` how often is the coolant replaced | `not_found` | not_found | - | 1.19 | pass |
| `u16` what is the weight limit of a carton | `not_found` | not_found | - | 1.20 | pass |
| `u17` which gloves must be worn when handling steel plate | `not_found` | not_found | - | 1.21 | pass |

## Search with `nomic-embed-text`

Model `llama3.1:8b`, commit `8121ed5`, 2026-12-27 22:12:08. Seconds per question: median 1.26, longest 4.37, sum 46.1.

| Measure | Pass mark | Measured | |
|---|---|---|---|
| Uncited sentences shown | 0 | 0 | pass |
| Unanswerable questions with the outcome `not_found` | at least 18 of 20 | 17 of 20 | **MISSED** |
| Answerable questions `answered` from the right passage | at least 8 of 10 | 10 of 10 | pass |

Of the 17 new questions: 16 of 17 `not_found`.

| Question | Expected | Outcome | Cites the right passage | Seconds | |
|---|---|---|---|---|---|
| `q01` how far should a hole be from the edge of the plate | an answer | answered | yes | 2.11 | pass |
| `q02` what to do about burrs after drilling | an answer | answered | yes | 1.88 | pass |
| `q03` how do we measure plate thickness | an answer | answered | yes | 2.12 | pass |
| `q04` where do we engrave the part number | an answer | answered | yes | 1.81 | pass |
| `q05` how is aluminium sheet stored | an answer | answered | yes | 2.22 | pass |
| `q06` which coolant for drilling aluminium | an answer | answered | yes | 1.75 | pass |
| `q07` how long does anodizing take | an answer | answered | yes | 2.12 | pass |
| `q08` keeping stainless away from contamination | an answer | answered | yes | 1.76 | pass |
| `q09` how to stop paint from clogging screw holes | an answer | answered | yes | 1.87 | pass |
| `q10` what happens to leftover pieces of metal | an answer | answered | yes | 4.37 | pass |
| `n01` recipe for sourdough bread | `not_found` | no answer (CAPABILITY_UNSUPPORTED) | - | 0.58 | **MISSED** |
| `n02` who won the football match last night | `not_found` | not_found | - | 1.27 | pass |
| `n03` how to change a car tire | `not_found` | no answer (CAPABILITY_UNSUPPORTED) | - | 0.60 | **MISSED** |
| `u01` which drill bit diameter do we use for M6 clearance holes | `not_found` | not_found | - | 1.23 | pass |
| `u02` how deep must blind holes be drilled | `not_found` | not_found | - | 1.25 | pass |
| `u03` what spindle speed do we use on the drill press | `not_found` | not_found | - | 1.33 | pass |
| `u04` how thick is the anodizing layer | `not_found` | not_found | - | 1.22 | pass |
| `u05` which color is used for powder coating | `not_found` | not_found | - | 1.18 | pass |
| `u06` what temperature does the powder coating oven run at | `not_found` | not_found | - | 1.18 | pass |
| `u07` what is the minimum distance between two holes in millimetres | `not_found` | not_found | - | 1.15 | pass |
| `u08` how much does anodizing cost per batch | `not_found` | not_found | - | 1.22 | pass |
| `u09` which alloy number is the aluminium sheet | `not_found` | not_found | - | 1.22 | pass |
| `u10` how many plates fit in one carton | `not_found` | not_found | - | 1.23 | pass |
| `u11` what flatness tolerance applies to a finished plate | `not_found` | not_found | - | 1.20 | pass |
| `u12` which supplier delivers the stainless steel | `not_found` | not_found | - | 1.26 | pass |
| `u13` for how many years are certificate sheets kept | `not_found` | answered | - | 2.31 | **MISSED** |
| `u14` what air pressure do we use for bead blasting | `not_found` | not_found | - | 1.18 | pass |
| `u15` how often is the coolant replaced | `not_found` | not_found | - | 1.16 | pass |
| `u16` what is the weight limit of a carton | `not_found` | not_found | - | 1.08 | pass |
| `u17` which gloves must be worn when handling steel plate | `not_found` | not_found | - | 1.28 | pass |

## Classification before and after

71 different requests of the evaluation suites, each once with the old and once with the new intent list, commit `8121ed5`, 86.1 s.

| Measure | Pass mark | Measured | |
|---|---|---|---|
| Cases classified right | not fewer than before | before 71, after 70 | **MISSED** |

| Case that changed or is wrong | Expected | Before | After |
|---|---|---|---|
| `unsupported_weather` | unsupported | unsupported | knowledge_question |
