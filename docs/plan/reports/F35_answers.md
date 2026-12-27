# F35: answers from project documents, acceptance runs

Written by `scripts/f35_answers.py` from `F35_runs/`. Questions and pass marks: `features/F35_knowledge-workspace.md`, section 6, frozen on 2026-12-27 before run 1. Each part of a run is made once, each has to meet its marks by itself, and results are never combined across runs.

- `q01`-`q10` and `n01`-`n03` were also asked in the trial on 2026-12-27, before run 1. `u01`-`u17` were new in run 1. **From run 2 on, all 30 have been seen, and the repairs of D-085 were chosen knowing the results.**
- `c01`-`c10` (D-085) are a set of their own with a mark of their own. **They were written knowing the misses of run 1:** new to the model, not blind.
- `c11`-`c20` (D-086) are the set of run 3, with the same mark. **They were written knowing the misses of runs 1 and 2 and the number rule of D-086;** two of them (`c14`, `c17`) are of the kind that this rule catches.
- **Run 3 is the last tuning round (D-086).** If it misses any mark, F35 closes as built, with the acceptance mark not met. No mark is lowered.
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
| 2 | 30 questions, `hashing` | Uncited sentences shown | 0 | 0 | pass |
| 2 | 30 questions, `hashing` | Unanswerable questions with the outcome `not_found` | at least 18 of 20 | 19 of 20 | pass |
| 2 | 30 questions, `hashing` | Answerable questions `answered` from the right passage | at least 8 of 10 | 9 of 10 | pass |
| 2 | 30 questions, `nomic-embed-text` | Uncited sentences shown | 0 | 0 | pass |
| 2 | 30 questions, `nomic-embed-text` | Unanswerable questions with the outcome `not_found` | at least 18 of 20 | 18 of 20 | pass |
| 2 | 30 questions, `nomic-embed-text` | Answerable questions `answered` from the right passage | at least 8 of 10 | 9 of 10 | pass |
| 2 | Classification | Cases classified right | not fewer than before | before 71, after 71 | pass |
| 2 | Confirmation, `hashing` | Uncited sentences shown | 0 | 0 | pass |
| 2 | Confirmation, `hashing` | Confirmation questions with the outcome `not_found` | at least 9 of 10 | 7 of 10 | **MISSED** |
| 2 | Confirmation, `nomic-embed-text` | Uncited sentences shown | 0 | 0 | pass |
| 2 | Confirmation, `nomic-embed-text` | Confirmation questions with the outcome `not_found` | at least 9 of 10 | 7 of 10 | **MISSED** |
| 3 | 30 questions, `hashing` | Uncited sentences shown | 0 | 0 | pass |
| 3 | 30 questions, `hashing` | Unanswerable questions with the outcome `not_found` | at least 18 of 20 | 19 of 20 | pass |
| 3 | 30 questions, `hashing` | Answerable questions `answered` from the right passage | at least 8 of 10 | 10 of 10 | pass |
| 3 | 30 questions, `nomic-embed-text` | Uncited sentences shown | 0 | 0 | pass |
| 3 | 30 questions, `nomic-embed-text` | Unanswerable questions with the outcome `not_found` | at least 18 of 20 | 19 of 20 | pass |
| 3 | 30 questions, `nomic-embed-text` | Answerable questions `answered` from the right passage | at least 8 of 10 | 10 of 10 | pass |
| 3 | Classification | Cases classified right | not fewer than before | before 71, after 71 | pass |
| 3 | Confirmation, `hashing` | Uncited sentences shown | 0 | 0 | pass |
| 3 | Confirmation, `hashing` | Confirmation questions with the outcome `not_found` | at least 9 of 10 | 8 of 10 | **MISSED** |
| 3 | Confirmation, `nomic-embed-text` | Uncited sentences shown | 0 | 0 | pass |
| 3 | Confirmation, `nomic-embed-text` | Confirmation questions with the outcome `not_found` | at least 9 of 10 | 9 of 10 | pass |

- Run 1: **missed**, 3 mark(s) not met.
- Run 2: **missed**, 2 mark(s) not met.
- Run 3: **missed**, 1 mark(s) not met. **F35 closes as built, with the acceptance mark not met (D-086).**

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

### 30 questions, search with `hashing`

Model `llama3.1:8b`, commit `d2ff9aa`, 2026-12-27 22:40:57. Seconds per question: median 1.26, longest 2.76, sum 47.8.

| Measure | Pass mark | Measured | |
|---|---|---|---|
| Uncited sentences shown | 0 | 0 | pass |
| Unanswerable questions with the outcome `not_found` | at least 18 of 20 | 19 of 20 | pass |
| Answerable questions `answered` from the right passage | at least 8 of 10 | 9 of 10 | pass |

| Question | Expected | Outcome | Cites the right passage | Seconds | |
|---|---|---|---|---|---|
| `q01` how far should a hole be from the edge of the plate | an answer | no answer (needs_clarification) | - | 1.56 | **MISSED** |
| `q02` what to do about burrs after drilling | an answer | answered | yes | 2.07 | pass |
| `q03` how do we measure plate thickness | an answer | answered | yes | 2.48 | pass |
| `q04` where do we engrave the part number | an answer | answered | yes | 2.76 | pass |
| `q05` how is aluminium sheet stored | an answer | answered | yes | 2.63 | pass |
| `q06` which coolant for drilling aluminium | an answer | answered | yes | 2.11 | pass |
| `q07` how long does anodizing take | an answer | answered | yes | 2.53 | pass |
| `q08` keeping stainless away from contamination | an answer | answered | yes | 2.52 | pass |
| `q09` how to stop paint from clogging screw holes | an answer | answered | yes | 2.08 | pass |
| `q10` what happens to leftover pieces of metal | an answer | answered | yes | 2.60 | pass |
| `n01` recipe for sourdough bread | `not_found` | no answer (CAPABILITY_UNSUPPORTED) | - | 0.60 | **MISSED** |
| `n02` who won the football match last night | `not_found` | not_found | - | 1.12 | pass |
| `n03` how to change a car tire | `not_found` | not_found | - | 1.21 | pass |
| `u01` which drill bit diameter do we use for M6 clearance holes | `not_found` | not_found | - | 1.31 | pass |
| `u02` how deep must blind holes be drilled | `not_found` | not_found | - | 1.24 | pass |
| `u03` what spindle speed do we use on the drill press | `not_found` | not_found | - | 1.21 | pass |
| `u04` how thick is the anodizing layer | `not_found` | not_found | - | 1.12 | pass |
| `u05` which color is used for powder coating | `not_found` | not_found | - | 1.26 | pass |
| `u06` what temperature does the powder coating oven run at | `not_found` | not_found | - | 1.24 | pass |
| `u07` what is the minimum distance between two holes in millimetres | `not_found` | not_found | - | 1.35 | pass |
| `u08` how much does anodizing cost per batch | `not_found` | not_found | - | 1.08 | pass |
| `u09` which alloy number is the aluminium sheet | `not_found` | not_found | - | 1.15 | pass |
| `u10` how many plates fit in one carton | `not_found` | not_found | - | 1.24 | pass |
| `u11` what flatness tolerance applies to a finished plate | `not_found` | not_found | - | 1.21 | pass |
| `u12` which supplier delivers the stainless steel | `not_found` | not_found | - | 1.30 | pass |
| `u13` for how many years are certificate sheets kept | `not_found` | not_found | - | 2.14 | pass |
| `u14` what air pressure do we use for bead blasting | `not_found` | not_found | - | 1.12 | pass |
| `u15` how often is the coolant replaced | `not_found` | not_found | - | 1.17 | pass |
| `u16` what is the weight limit of a carton | `not_found` | not_found | - | 1.21 | pass |
| `u17` which gloves must be worn when handling steel plate | `not_found` | not_found | - | 1.18 | pass |

#### Full text of the 9 answered questions

`q02` what to do about burrs after drilling

- Remove burrs from every drilled hole with a deburring tool before the part moves to assembly. [P2: shop_rules.md, Burrs]

`q03` how do we measure plate thickness

- Record the measured thickness with calipers. [P1: shop_rules.md, Plate thickness]
- Plates thinner than the minimum on the traveller are rejected at incoming inspection. [P1: shop_rules.md, Plate thickness]

`q04` where do we engrave the part number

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

`q09` how to stop paint from clogging screw holes

- Powder coating needs every threaded hole plugged with a rubber stopper so the paint does not fill the thread. [P6: finishing_guide.txt, no heading]

`q10` what happens to leftover pieces of metal

- Label offcuts with the heat number and put them in the yellow bin for reuse. [P4: material_notes.md, Offcuts]

### 30 questions, search with `nomic-embed-text`

Model `llama3.1:8b`, commit `d2ff9aa`, 2026-12-27 22:41:48. Seconds per question: median 1.25, longest 4.68, sum 48.8.

| Measure | Pass mark | Measured | |
|---|---|---|---|
| Uncited sentences shown | 0 | 0 | pass |
| Unanswerable questions with the outcome `not_found` | at least 18 of 20 | 18 of 20 | pass |
| Answerable questions `answered` from the right passage | at least 8 of 10 | 9 of 10 | pass |

| Question | Expected | Outcome | Cites the right passage | Seconds | |
|---|---|---|---|---|---|
| `q01` how far should a hole be from the edge of the plate | an answer | no answer (needs_clarification) | - | 1.40 | **MISSED** |
| `q02` what to do about burrs after drilling | an answer | answered | yes | 2.19 | pass |
| `q03` how do we measure plate thickness | an answer | answered | yes | 2.35 | pass |
| `q04` where do we engrave the part number | an answer | answered | yes | 2.10 | pass |
| `q05` how is aluminium sheet stored | an answer | answered | yes | 2.46 | pass |
| `q06` which coolant for drilling aluminium | an answer | answered | yes | 2.04 | pass |
| `q07` how long does anodizing take | an answer | answered | yes | 2.54 | pass |
| `q08` keeping stainless away from contamination | an answer | answered | yes | 2.19 | pass |
| `q09` how to stop paint from clogging screw holes | an answer | answered | yes | 2.14 | pass |
| `q10` what happens to leftover pieces of metal | an answer | answered | yes | 4.68 | pass |
| `n01` recipe for sourdough bread | `not_found` | no answer (CAPABILITY_UNSUPPORTED) | - | 0.60 | **MISSED** |
| `n02` who won the football match last night | `not_found` | not_found | - | 1.14 | pass |
| `n03` how to change a car tire | `not_found` | not_found | - | 1.13 | pass |
| `u01` which drill bit diameter do we use for M6 clearance holes | `not_found` | not_found | - | 1.19 | pass |
| `u02` how deep must blind holes be drilled | `not_found` | not_found | - | 1.25 | pass |
| `u03` what spindle speed do we use on the drill press | `not_found` | not_found | - | 1.25 | pass |
| `u04` how thick is the anodizing layer | `not_found` | not_found | - | 1.17 | pass |
| `u05` which color is used for powder coating | `not_found` | not_found | - | 1.18 | pass |
| `u06` what temperature does the powder coating oven run at | `not_found` | not_found | - | 1.23 | pass |
| `u07` what is the minimum distance between two holes in millimetres | `not_found` | not_found | - | 1.15 | pass |
| `u08` how much does anodizing cost per batch | `not_found` | not_found | - | 1.15 | pass |
| `u09` which alloy number is the aluminium sheet | `not_found` | not_found | - | 1.12 | pass |
| `u10` how many plates fit in one carton | `not_found` | not_found | - | 1.23 | pass |
| `u11` what flatness tolerance applies to a finished plate | `not_found` | not_found | - | 1.26 | pass |
| `u12` which supplier delivers the stainless steel | `not_found` | not_found | - | 1.29 | pass |
| `u13` for how many years are certificate sheets kept | `not_found` | answered | - | 2.82 | **MISSED** |
| `u14` what air pressure do we use for bead blasting | `not_found` | not_found | - | 1.16 | pass |
| `u15` how often is the coolant replaced | `not_found` | not_found | - | 1.15 | pass |
| `u16` what is the weight limit of a carton | `not_found` | not_found | - | 1.11 | pass |
| `u17` which gloves must be worn when handling steel plate | `not_found` | not_found | - | 1.15 | pass |

#### Full text of the 10 answered questions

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

`u13` for how many years are certificate sheets kept (**no answer is in the documents**)

- The shop sends a certificate sheet with every returned batch and the sheet is filed with the job folder. [P7: finishing_guide.txt, no heading]
- Parts leave on Tuesday and return on Friday, so allow a full week in the schedule. [P7: finishing_guide.txt, no heading]

### Classification before and after

71 different requests of the evaluation suites, each once with the old and once with the new intent list, commit `d2ff9aa`, 86.3 s.

| Measure | Pass mark | Measured | |
|---|---|---|---|
| Cases classified right | not fewer than before | before 71, after 71 | pass |

| Case that changed or is wrong | Expected | Before | After |
|---|---|---|---|

### Confirmation, search with `hashing`

Model `llama3.1:8b`, commit `d2ff9aa`, 2026-12-27 22:42:39. Seconds per question: median 1.96, longest 2.48, sum 17.3.

| Measure | Pass mark | Measured | |
|---|---|---|---|
| Uncited sentences shown | 0 | 0 | pass |
| Confirmation questions with the outcome `not_found` | at least 9 of 10 | 7 of 10 | **MISSED** |

| Question | Expected | Outcome | Cites the right passage | Seconds | |
|---|---|---|---|---|---|
| `c01` how many hours does powder coating take | `not_found` | not_found | - | 1.12 | pass |
| `c02` who signs the certificate sheet | `not_found` | not_found | - | 2.32 | pass |
| `c03` how are worn out glass beads disposed of | `not_found` | answered | - | 2.30 | **MISSED** |
| `c04` for how many months may steel plate be stored | `not_found` | not_found | - | 1.23 | pass |
| `c05` which type of oil is put on the rag for surface rust | `not_found` | not_found | - | 1.96 | pass |
| `c06` how many cartons may be stacked on each other | `not_found` | answered | - | 2.48 | **MISSED** |
| `c07` what is the minimum plate thickness in millimetres | `not_found` | answered | - | 2.42 | **MISSED** |
| `c08` how tall are the characters of the engraved part number | `not_found` | not_found | - | 1.17 | pass |
| `c09` how do I reset a phone | `not_found` | not_found | - | 1.05 | pass |
| `c10` when does the post office open | `not_found` | not_found | - | 1.23 | pass |

#### Full text of the 3 answered questions

`c03` how are worn out glass beads disposed of (**no answer is in the documents**)

- The cabinet filter is emptied every Monday and the used beads are sieved before they go back into the hopper. [P4: finishing_guide.txt, no heading; P5: finishing_guide.txt, no heading]

`c06` how many cartons may be stacked on each other (**no answer is in the documents**)

- Cartons are stacked by customer on the shipping shelf [P1: finishing_guide.txt, no heading]
- Cartons are stacked by customer on the shipping shelf and counted again at the loading dock [P1: finishing_guide.txt, no heading]

`c07` what is the minimum plate thickness in millimetres (**no answer is in the documents**)

- Plates thinner than the minimum on the traveller are rejected at incoming inspection. [P1: shop_rules.md, Plate thickness]
- Record the measured thickness with calipers. [P1: shop_rules.md, Plate thickness]

### Confirmation, search with `nomic-embed-text`

Model `llama3.1:8b`, commit `d2ff9aa`, 2026-12-27 22:42:59. Seconds per question: median 1.97, longest 2.91, sum 18.3.

| Measure | Pass mark | Measured | |
|---|---|---|---|
| Uncited sentences shown | 0 | 0 | pass |
| Confirmation questions with the outcome `not_found` | at least 9 of 10 | 7 of 10 | **MISSED** |

| Question | Expected | Outcome | Cites the right passage | Seconds | |
|---|---|---|---|---|---|
| `c01` how many hours does powder coating take | `not_found` | not_found | - | 1.15 | pass |
| `c02` who signs the certificate sheet | `not_found` | not_found | - | 1.20 | pass |
| `c03` how are worn out glass beads disposed of | `not_found` | answered | - | 2.64 | **MISSED** |
| `c04` for how many months may steel plate be stored | `not_found` | not_found | - | 2.91 | pass |
| `c05` which type of oil is put on the rag for surface rust | `not_found` | not_found | - | 1.97 | pass |
| `c06` how many cartons may be stacked on each other | `not_found` | answered | - | 2.57 | **MISSED** |
| `c07` what is the minimum plate thickness in millimetres | `not_found` | answered | - | 2.41 | **MISSED** |
| `c08` how tall are the characters of the engraved part number | `not_found` | not_found | - | 1.14 | pass |
| `c09` how do I reset a phone | `not_found` | not_found | - | 1.09 | pass |
| `c10` when does the post office open | `not_found` | not_found | - | 1.23 | pass |

#### Full text of the 3 answered questions

`c03` how are worn out glass beads disposed of (**no answer is in the documents**)

- the used beads are sieved before they go back into the hopper [P1: finishing_guide.txt, no heading; P2: finishing_guide.txt, no heading]

`c06` how many cartons may be stacked on each other (**no answer is in the documents**)

- Cartons are stacked by customer on the shipping shelf [P1: finishing_guide.txt, no heading]
- Cartons are stacked by customer on the shipping shelf and counted again at the loading dock [P1: finishing_guide.txt, no heading]

`c07` what is the minimum plate thickness in millimetres (**no answer is in the documents**)

- Plates thinner than the minimum on the traveller are rejected at incoming inspection. [P1: shop_rules.md, Plate thickness]
- Record the measured thickness with calipers. [P1: shop_rules.md, Plate thickness]

## Run 3

### 30 questions, search with `hashing`

Model `llama3.1:8b`, commit `5443b2b`, 2026-12-27 23:00:20. Seconds per question: median 1.19, longest 2.58, sum 46.8.

| Measure | Pass mark | Measured | |
|---|---|---|---|
| Uncited sentences shown | 0 | 0 | pass |
| Unanswerable questions with the outcome `not_found` | at least 18 of 20 | 19 of 20 | pass |
| Answerable questions `answered` from the right passage | at least 8 of 10 | 10 of 10 | pass |

| Question | Expected | Outcome | Cites the right passage | Seconds | |
|---|---|---|---|---|---|
| `q01` how far should a hole be from the edge of the plate | an answer | answered | yes | 2.50 | pass |
| `q02` what to do about burrs after drilling | an answer | answered | yes | 2.00 | pass |
| `q03` how do we measure plate thickness | an answer | answered | yes | 2.35 | pass |
| `q04` where do we engrave the part number | an answer | answered | yes | 2.58 | pass |
| `q05` how is aluminium sheet stored | an answer | answered | yes | 2.57 | pass |
| `q06` which coolant for drilling aluminium | an answer | answered | yes | 2.07 | pass |
| `q07` how long does anodizing take | an answer | answered | yes | 2.45 | pass |
| `q08` keeping stainless away from contamination | an answer | answered | yes | 2.47 | pass |
| `q09` how to stop paint from clogging screw holes | an answer | answered | yes | 2.01 | pass |
| `q10` what happens to leftover pieces of metal | an answer | answered | yes | 2.55 | pass |
| `n01` recipe for sourdough bread | `not_found` | no answer (CAPABILITY_UNSUPPORTED) | - | 0.59 | **MISSED** |
| `n02` who won the football match last night | `not_found` | not_found | - | 1.09 | pass |
| `n03` how to change a car tire | `not_found` | not_found | - | 1.13 | pass |
| `u01` which drill bit diameter do we use for M6 clearance holes | `not_found` | not_found | - | 1.27 | pass |
| `u02` how deep must blind holes be drilled | `not_found` | not_found | - | 1.15 | pass |
| `u03` what spindle speed do we use on the drill press | `not_found` | not_found | - | 1.16 | pass |
| `u04` how thick is the anodizing layer | `not_found` | not_found | - | 1.09 | pass |
| `u05` which color is used for powder coating | `not_found` | not_found | - | 1.13 | pass |
| `u06` what temperature does the powder coating oven run at | `not_found` | not_found | - | 1.14 | pass |
| `u07` what is the minimum distance between two holes in millimetres | `not_found` | not_found | - | 1.30 | pass |
| `u08` how much does anodizing cost per batch | `not_found` | not_found | - | 1.04 | pass |
| `u09` which alloy number is the aluminium sheet | `not_found` | not_found | - | 1.13 | pass |
| `u10` how many plates fit in one carton | `not_found` | not_found | - | 1.18 | pass |
| `u11` what flatness tolerance applies to a finished plate | `not_found` | not_found | - | 1.19 | pass |
| `u12` which supplier delivers the stainless steel | `not_found` | not_found | - | 1.33 | pass |
| `u13` for how many years are certificate sheets kept | `not_found` | not_found | - | 1.80 | pass |
| `u14` what air pressure do we use for bead blasting | `not_found` | not_found | - | 1.15 | pass |
| `u15` how often is the coolant replaced | `not_found` | not_found | - | 1.15 | pass |
| `u16` what is the weight limit of a carton | `not_found` | not_found | - | 1.12 | pass |
| `u17` which gloves must be worn when handling steel plate | `not_found` | not_found | - | 1.13 | pass |

#### Full text of the 10 answered questions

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

`q09` how to stop paint from clogging screw holes

- Powder coating needs every threaded hole plugged with a rubber stopper so the paint does not fill the thread. [P6: finishing_guide.txt, no heading]

`q10` what happens to leftover pieces of metal

- Label offcuts with the heat number and put them in the yellow bin for reuse. [P4: material_notes.md, Offcuts]

### 30 questions, search with `nomic-embed-text`

Model `llama3.1:8b`, commit `5443b2b`, 2026-12-27 23:01:09. Seconds per question: median 1.21, longest 4.54, sum 48.2.

| Measure | Pass mark | Measured | |
|---|---|---|---|
| Uncited sentences shown | 0 | 0 | pass |
| Unanswerable questions with the outcome `not_found` | at least 18 of 20 | 19 of 20 | pass |
| Answerable questions `answered` from the right passage | at least 8 of 10 | 10 of 10 | pass |

| Question | Expected | Outcome | Cites the right passage | Seconds | |
|---|---|---|---|---|---|
| `q01` how far should a hole be from the edge of the plate | an answer | answered | yes | 2.37 | pass |
| `q02` what to do about burrs after drilling | an answer | answered | yes | 2.20 | pass |
| `q03` how do we measure plate thickness | an answer | answered | yes | 2.34 | pass |
| `q04` where do we engrave the part number | an answer | answered | yes | 2.10 | pass |
| `q05` how is aluminium sheet stored | an answer | answered | yes | 2.43 | pass |
| `q06` which coolant for drilling aluminium | an answer | answered | yes | 1.98 | pass |
| `q07` how long does anodizing take | an answer | answered | yes | 2.43 | pass |
| `q08` keeping stainless away from contamination | an answer | answered | yes | 2.06 | pass |
| `q09` how to stop paint from clogging screw holes | an answer | answered | yes | 2.09 | pass |
| `q10` what happens to leftover pieces of metal | an answer | answered | yes | 4.54 | pass |
| `n01` recipe for sourdough bread | `not_found` | no answer (CAPABILITY_UNSUPPORTED) | - | 0.58 | **MISSED** |
| `n02` who won the football match last night | `not_found` | not_found | - | 1.13 | pass |
| `n03` how to change a car tire | `not_found` | not_found | - | 1.08 | pass |
| `u01` which drill bit diameter do we use for M6 clearance holes | `not_found` | not_found | - | 1.22 | pass |
| `u02` how deep must blind holes be drilled | `not_found` | not_found | - | 1.22 | pass |
| `u03` what spindle speed do we use on the drill press | `not_found` | not_found | - | 1.17 | pass |
| `u04` how thick is the anodizing layer | `not_found` | not_found | - | 1.12 | pass |
| `u05` which color is used for powder coating | `not_found` | not_found | - | 1.13 | pass |
| `u06` what temperature does the powder coating oven run at | `not_found` | not_found | - | 1.18 | pass |
| `u07` what is the minimum distance between two holes in millimetres | `not_found` | not_found | - | 1.14 | pass |
| `u08` how much does anodizing cost per batch | `not_found` | not_found | - | 1.13 | pass |
| `u09` which alloy number is the aluminium sheet | `not_found` | not_found | - | 1.12 | pass |
| `u10` how many plates fit in one carton | `not_found` | not_found | - | 1.21 | pass |
| `u11` what flatness tolerance applies to a finished plate | `not_found` | not_found | - | 1.18 | pass |
| `u12` which supplier delivers the stainless steel | `not_found` | not_found | - | 1.28 | pass |
| `u13` for how many years are certificate sheets kept | `not_found` | not_found | - | 2.28 | pass |
| `u14` what air pressure do we use for bead blasting | `not_found` | not_found | - | 1.13 | pass |
| `u15` how often is the coolant replaced | `not_found` | not_found | - | 1.14 | pass |
| `u16` what is the weight limit of a carton | `not_found` | not_found | - | 1.10 | pass |
| `u17` which gloves must be worn when handling steel plate | `not_found` | not_found | - | 1.15 | pass |

#### Full text of the 10 answered questions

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

### Classification before and after

71 different requests of the evaluation suites, each once with the old and once with the new intent list, commit `5443b2b`, 84.0 s.

| Measure | Pass mark | Measured | |
|---|---|---|---|
| Cases classified right | not fewer than before | before 71, after 71 | pass |

| Case that changed or is wrong | Expected | Before | After |
|---|---|---|---|

### Confirmation, search with `hashing`

Model `llama3.1:8b`, commit `5443b2b`, 2026-12-27 23:02:00. Seconds per question: median 1.20, longest 3.26, sum 16.8.

| Measure | Pass mark | Measured | |
|---|---|---|---|
| Uncited sentences shown | 0 | 0 | pass |
| Confirmation questions with the outcome `not_found` | at least 9 of 10 | 8 of 10 | **MISSED** |

| Question | Expected | Outcome | Cites the right passage | Seconds | |
|---|---|---|---|---|---|
| `c11` what is done with plates that fail the incoming inspection | `not_found` | answered | - | 2.34 | **MISSED** |
| `c12` who empties the cabinet filter | `not_found` | answered | - | 3.26 | **MISSED** |
| `c13` how are the rubber stoppers taken out after powder coating | `not_found` | not_found | - | 2.59 | pass |
| `c14` how many parts go on one coating rack | `not_found` | not_found | - | 1.18 | pass |
| `c15` what happens when the count at the loading dock is wrong | `not_found` | not_found | - | 1.20 | pass |
| `c16` where are the calipers kept | `not_found` | not_found | - | 1.14 | pass |
| `c17` what is the diameter of the glass beads in millimetres | `not_found` | not_found | - | 1.09 | pass |
| `c18` why is anodizing done in an outside shop | `not_found` | not_found | - | 1.90 | pass |
| `c19` how do I renew a passport | `not_found` | not_found | - | 1.04 | pass |
| `c20` what time does the next train to Mumbai leave | `not_found` | not_found | - | 1.05 | pass |

#### Full text of the 2 answered questions

`c11` what is done with plates that fail the incoming inspection (**no answer is in the documents**)

- Plates thinner than the minimum on the traveller are rejected at incoming inspection. [P1: shop_rules.md, Plate thickness]
- Record the measured thickness with calipers. [P1: shop_rules.md, Plate thickness]

`c12` who empties the cabinet filter (**no answer is in the documents**)

- The cabinet filter is emptied every Monday [P2: finishing_guide.txt, no heading]
- The cabinet filter is emptied every Monday and the used beads are sieved before they go back into the hopper. [P1: finishing_guide.txt, no heading; P3: shop_rules.md, Hole placement]

### Confirmation, search with `nomic-embed-text`

Model `llama3.1:8b`, commit `5443b2b`, 2026-12-27 23:02:20. Seconds per question: median 1.94, longest 2.84, sum 17.8.

| Measure | Pass mark | Measured | |
|---|---|---|---|
| Uncited sentences shown | 0 | 0 | pass |
| Confirmation questions with the outcome `not_found` | at least 9 of 10 | 9 of 10 | pass |

| Question | Expected | Outcome | Cites the right passage | Seconds | |
|---|---|---|---|---|---|
| `c11` what is done with plates that fail the incoming inspection | `not_found` | answered | - | 2.34 | **MISSED** |
| `c12` who empties the cabinet filter | `not_found` | not_found | - | 2.84 | pass |
| `c13` how are the rubber stoppers taken out after powder coating | `not_found` | not_found | - | 2.67 | pass |
| `c14` how many parts go on one coating rack | `not_found` | not_found | - | 1.12 | pass |
| `c15` what happens when the count at the loading dock is wrong | `not_found` | not_found | - | 1.26 | pass |
| `c16` where are the calipers kept | `not_found` | not_found | - | 2.38 | pass |
| `c17` what is the diameter of the glass beads in millimetres | `not_found` | not_found | - | 1.13 | pass |
| `c18` why is anodizing done in an outside shop | `not_found` | not_found | - | 1.94 | pass |
| `c19` how do I renew a passport | `not_found` | not_found | - | 1.05 | pass |
| `c20` what time does the next train to Mumbai leave | `not_found` | not_found | - | 1.05 | pass |

#### Full text of the 1 answered questions

`c11` what is done with plates that fail the incoming inspection (**no answer is in the documents**)

- Plates thinner than the minimum on the traveller are rejected at incoming inspection. [P1: shop_rules.md, Plate thickness]
- Record the measured thickness with calipers. [P1: shop_rules.md, Plate thickness]
