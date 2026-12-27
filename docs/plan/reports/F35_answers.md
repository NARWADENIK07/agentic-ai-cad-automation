# F35: answers from project documents, acceptance runs

Written by `scripts/f35_answers.py` from `F35_runs/`. Questions and pass marks: `features/F35_knowledge-workspace.md`, section 6, frozen on 2026-12-27 before run 1. Each part of a run is made once, each has to meet its marks by itself, and results are never combined across runs.

- `q01`-`q10` and `n01`-`n03` were also asked in the trial on 2026-12-27, before run 1. `u01`-`u17` were new in run 1. **From run 2 on, all 30 have been seen, and the repairs of D-085 were chosen knowing the results.**
- `c01`-`c10` (D-085) are a set of their own with a mark of their own. **They were written knowing the misses of run 1:** new to the model, not blind.
- The marks do not see whether a cited sentence answers the question. Read the full texts of the answered questions.

## Every run

| Run | Part | Measure | Pass mark | Measured | |
|---|---|---|---|---|---|
| 1 | 30 questions, `hashing` | Uncited sentences shown | 0 | 0 | pass |
| 1 | 30 questions, `hashing` | Unanswerable questions with the outcome `not_found` | at least 18 of 20 | 17 of 20 | **MISSED** |
| 1 | 30 questions, `hashing` | Answerable questions `answered` from the right passage | at least 8 of 10 | 10 of 10 | pass |
| 1 | 30 questions, `nomic-embed-text` | Uncited sentences shown | 0 | 0 | pass |
| 1 | 30 questions, `nomic-embed-text` | Unanswerable questions with the outcome `not_found` | at least 18 of 20 | 17 of 20 | **MISSED** |
| 1 | 30 questions, `nomic-embed-text` | Answerable questions `answered` from the right passage | at least 8 of 10 | 10 of 10 | pass |
| 1 | Classification | Cases classified right | not fewer than before | before 71, after 70 | **MISSED** |
| 2 | 30 questions, `hashing` | - | - | not run | |
| 2 | 30 questions, `nomic-embed-text` | - | - | not run | |
| 2 | Classification | - | - | not run | |
| 2 | Confirmation, `hashing` | - | - | not run | |
| 2 | Confirmation, `nomic-embed-text` | - | - | not run | |

## Run 1

### 30 questions, search with `hashing`

Model `llama3.1:8b`, commit `8121ed5`, 2026-12-27 22:11:20. Seconds per question: median 1.28, longest 2.39, sum 45.0.

| Measure | Pass mark | Measured | |
|---|---|---|---|
| Uncited sentences shown | 0 | 0 | pass |
| Unanswerable questions with the outcome `not_found` | at least 18 of 20 | 17 of 20 | **MISSED** |
| Answerable questions `answered` from the right passage | at least 8 of 10 | 10 of 10 | pass |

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

#### Full text of the 11 answered questions

`q01` how far should a hole be from the edge of the plate

- Keep each hole center well away from the plate edge so the material around it does not tear. [P2: shop_rules.md, Hole placement]
- The inspector checks the edge distance before release. [P2: shop_rules.md, Hole placement]

`q02` what to do about burrs after drilling

- Remove burrs from every drilled hole with a deburring tool before the part moves to assembly. [P2: shop_rules.md, Burrs]

`q03` how do we measure plate thickness

- Record the measured thickness with calipers. [P1: shop_rules.md, Plate thickness]
- Plates thinner than the minimum on the traveller are rejected at incoming inspection. [P1: shop_rules.md, Plate thickness]

`q04` where do we engrave the part number

- Mark the part number with a vibrating engraver on the lower right corner of the plate. [P1: shop_rules.md, Labeling]
- Mark the part number with a vibrating engraver on the lower right corner of the plate. [P1: shop_rules.md, Labeling]

`q05` how is aluminium sheet stored

- Aluminium sheet arrives in the T6 temper and is stored flat on wooden racks to avoid dents. [P1: material_notes.md, Aluminium stock]
- Use fine glass beads for aluminium and keep the nozzle moving. [P3: finishing_guide.txt, no heading]

`q06` which coolant for drilling aluminium

- Use water-soluble coolant when drilling aluminium to keep chips from welding to the drill bit. [P1: material_notes.md, Cutting fluid]

`q07` how long does anodizing take

- Parts leave on Tuesday and return on Friday, so allow a full week in the schedule. [P3: finishing_guide.txt, no heading]
- Parts leave on Tuesday and return on Friday [P3: finishing_guide.txt, no heading]

`q08` keeping stainless away from contamination

- Stainless parts must never touch carbon steel tools, which cause contamination and later rust spots. [P1: material_notes.md, Stainless]
- Stainless parts must never touch carbon steel tools, which cause contamination and later rust spots. [P1: material_notes.md, Stainless]

`q09` how to stop paint from clogging screw holes

- Powder coating needs every threaded hole plugged with a rubber stopper so the paint does not fill the thread. [P6: finishing_guide.txt, no heading]

`q10` what happens to leftover pieces of metal

- Label offcuts with the heat number and put them in the yellow bin for reuse. [P4: material_notes.md, Offcuts]
- Label offcuts with the heat number and put them in the yellow bin for reuse. [P4: material_notes.md, Offcuts]

`u13` for how many years are certificate sheets kept (**no answer is in the documents**)

- The shop sends a certificate sheet with every returned batch and the sheet is filed with the job folder. [P1: finishing_guide.txt, no heading]

### 30 questions, search with `nomic-embed-text`

Model `llama3.1:8b`, commit `8121ed5`, 2026-12-27 22:12:08. Seconds per question: median 1.26, longest 4.37, sum 46.1.

| Measure | Pass mark | Measured | |
|---|---|---|---|
| Uncited sentences shown | 0 | 0 | pass |
| Unanswerable questions with the outcome `not_found` | at least 18 of 20 | 17 of 20 | **MISSED** |
| Answerable questions `answered` from the right passage | at least 8 of 10 | 10 of 10 | pass |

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

#### Full text of the 11 answered questions

`q01` how far should a hole be from the edge of the plate

- Keep each hole center well away from the plate edge so the material around it does not tear. [P1: shop_rules.md, Hole placement]
- The inspector checks the edge distance before release. [P1: shop_rules.md, Hole placement]

`q02` what to do about burrs after drilling

- Remove burrs from every drilled hole with a deburring tool before the part moves to assembly. [P1: shop_rules.md, Burrs]

`q03` how do we measure plate thickness

- Record the measured thickness with calipers. [P1: shop_rules.md, Plate thickness]
- Plates thinner than the minimum on the traveller are rejected at incoming inspection. [P1: shop_rules.md, Plate thickness]

`q04` where do we engrave the part number

- Mark the part number with a vibrating engraver on the lower right corner of the plate. [P1: shop_rules.md, Labeling]

`q05` how is aluminium sheet stored

- Aluminium sheet arrives in the T6 temper and is stored flat on wooden racks to avoid dents. [P1: material_notes.md, Aluminium stock]
- Use fine glass beads for aluminium [P6: finishing_guide.txt, no heading]

`q06` which coolant for drilling aluminium

- Use water-soluble coolant when drilling aluminium to keep chips from welding to the drill bit. [P1: material_notes.md, Cutting fluid]

`q07` how long does anodizing take

- Parts leave on Tuesday and return on Friday, so allow a full week in the schedule. [P1: finishing_guide.txt, no heading]
- Parts leave on Tuesday and return on Friday [P1: finishing_guide.txt, no heading]

`q08` keeping stainless away from contamination

- Stainless parts must never touch carbon steel tools, which cause contamination and later rust spots. [P1: material_notes.md, Stainless]

`q09` how to stop paint from clogging screw holes

- Powder coating needs every threaded hole plugged with a rubber stopper so the paint does not fill the thread. [P7: finishing_guide.txt, no heading]

`q10` what happens to leftover pieces of metal

- Label offcuts with the heat number and put them in the yellow bin for reuse. [P7: material_notes.md, Offcuts]
- Surface rust is wiped off with an oiled rag. [P2: material_notes.md, Steel stock]
- Labelled cartons are stacked by customer on the shipping shelf and counted again at the loading dock. [P4: finishing_guide.txt, no heading]
- Label offcuts with the heat number and put them in the yellow bin for reuse. [P7: material_notes.md, Offcuts]
- Label offcuts with the heat number and put them in the yellow bin for reuse. [P7: material_notes.md, Offcuts]
- Label offcuts with the heat number and put them in the yellow bin for reuse. [P7: material_notes.md, Offcuts]

`u13` for how many years are certificate sheets kept (**no answer is in the documents**)

- The shop sends a certificate sheet with every returned batch and the sheet is filed with the job folder. [P7: finishing_guide.txt, no heading]
- Parts leave on Tuesday and return on Friday, so allow a full week in the schedule. [P7: finishing_guide.txt, no heading]

### Classification before and after

71 different requests of the evaluation suites, each once with the old and once with the new intent list, commit `8121ed5`, 86.1 s.

| Measure | Pass mark | Measured | |
|---|---|---|---|
| Cases classified right | not fewer than before | before 71, after 70 | **MISSED** |

| Case that changed or is wrong | Expected | Before | After |
|---|---|---|---|
| `unsupported_weather` | unsupported | unsupported | knowledge_question |

## Run 2

30 questions, `hashing`: not run.

30 questions, `nomic-embed-text`: not run.

Classification: not run.

Confirmation, `hashing`: not run.

Confirmation, `nomic-embed-text`: not run.
