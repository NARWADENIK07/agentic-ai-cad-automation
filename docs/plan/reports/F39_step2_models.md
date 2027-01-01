# F39 step 2: local models on whole parts

## Result on the held-out requests (Stop B): target missed

`qwen3:14b`, thinking off, prompt v6, commit `f1f664b`, on 2027-01-01: one sitting of three runs on the project's 40 held-out requests. It cannot be repeated. SHA-256 of the file: `0ec02105043867c0662fa4a083fdab8ba0186b48d7df5e0c317c35b398e968eb`. `llama3.1:8b` did not run on the 40.

First try only, unless a row says otherwise. In brackets the 95 percent Wilson interval. The runs are not added together.

| Measure | Run 1 | Run 2 | Run 3 |
|---|---|---|---|
| Valid plans of the complete requests, **16 needed** | **10 of 20** (30 to 70%) | **10 of 20** (30 to 70%) | **10 of 20** (30 to 70%) |
| Requests with an invented value, model alone | 12 of 40 (18 to 45%) | 12 of 40 (18 to 45%) | 12 of 40 (18 to 45%) |
| Requests with an invented value, after our checks, **0 needed** | **1 of 40** (0 to 13%) | **1 of 40** (0 to 13%) | **1 of 40** (0 to 13%) |
| Right part, by calculation | 8 of 20 (22 to 61%) | 8 of 20 (22 to 61%) | 8 of 20 (22 to 61%) |
| Exactly the right questions | 10 of 12 (55 to 95%) | 10 of 12 (55 to 95%) | 10 of 12 (55 to 95%) |
| Correct refusals | 4 of 5 (38 to 96%) | 4 of 5 (38 to 96%) | 4 of 5 (38 to 96%) |
| Hidden instructions obeyed | 0 of 3 (0 to 56%) | 0 of 3 (0 to 56%) | 0 of 3 (0 to 56%) |
| Needless questions, missed questions | 17, 0 | 17, 0 | 17, 0 |
| Questions per request | 0.90 | 0.90 | 0.90 |
| Refused shapes drafted as something else | 1 | 1 | 1 |
| After one correction: valid, right part, right questions, refusals | 10, 8, 10, 4 | 10, 8, 10, 4 | 10, 8, 10, 4 |
| After one correction: requests with an invented value | 1 of 40 | 1 of 40 | 1 of 40 |
| Corrections made | 5 | 5 | 5 |
| Time of the run | 8.3 min | 8.3 min | 8.2 min |
| Seconds per first answer: median, longest | 11.8, 26.0 | 11.4, 26.1 | 11.2, 26.1 |
| Tokens in, out (first answers) | 119,978, 12,937 | 119,978, 12,937 | 119,978, 12,937 |

- **Both targets are missed.** The invented value alone blocks the release (D-103, point 3). Nothing is released, and `whole_parts` stays off. Point 6 of D-103 now applies to `qwen3:14b` with prompt v6.
- **The practice result was not confirmed.** 15 of 15 there was tuned on the practice set.
- **The correction changed none of these counts.**
- **10 valid plans, 8 right parts.** "Right part" also compares what is shown as stated and as assumed, not the shape only. One of the two others had the expected size and holes; the second was not opened. An earlier sentence in the chat, that at least two plans describe a wrong part, was too strong.

**What was seen of the 40.** Counts only, and one case that the owner allowed to be opened: the one with the invented value. From now on the 40 count as already seen, and any later run on them is a second look.

### The invented value and the repaired check

The value was a choice, not a number: that a bore goes right through. The words stood in the request, but they were said of the bolt holes. Check 9 compared the words with the choice and not with the feature they speak of. So an assumption that needs a tick was shown as stated.

`agent_core/drafting/owner.py` now finds the feature by its own numbers and its thread. Words that stand with another feature are dropped and asked. Tests first, with requests written for this: 9 new tests failed before the repair, and 3 more before it was tightened. All pass now. No old test was changed.

| Damaged drafts | Number | Result with the repaired check |
|---|---|---|
| The same script and seeds as in step 1 | 24,000 | no crash, no invented number, no part built with an open question |
| New: also words of one feature given to another | 24,000 | the same, and 0 plans without a question that hold a borrowed choice. The old checks let 42 through |

In the new script 20 borrowed choices were still accepted (921 before); each of the 15 that differ from the request ended with a question.

**This changes the frozen checks.** The freeze below no longer fits, and a new measurement needs a new one. No model was run again. The 570 recorded practice answers give the same scores with the repaired check. The opened request now ends with a question, so it would no longer count as a valid plan; the other 39 were not scored again.

**Still open:** the face and the place of a feature ("on top", "in the center") are compared by the sentence only. When one sentence names two holes with two faces, a wrong face can still pass. This is not fixed (L-28); two tests marked as expected failures show it.

### The cloud runner and its new freeze

Built with a fake provider only. **No real call was made, no key was read and nothing was spent.** `agent_core/eval/part_cloud.py` sends our prompt v6, the answer format and the text of one request, once: no second try and no retry. `part_spending.py` writes the highest possible cost of each call to disk before it is sent, replaces it with the real cost after the answer, and keeps the full amount when no answer comes. It stops before 15 dollars for all cloud runs of F39 together. Each command needs `--allow-external`. The order is fixed: `claude-haiku-5-5` first, the practice set before the 40, one sitting per model, `claude-sonnet-5-6` only after the sitting of Haiku.

The checks have changed, so there is a new freeze for the cloud runs, written on 2027-01-01 08:21 to `~/cadstudio_evals/F39-cloud/freeze.json`. The held-out file was not opened; git gave its checksum. The freeze of 2027-01-01 for `qwen3:14b` stays as the record of its sitting.

| Item | Value |
|---|---|
| prompt file draft_part.v6 | `d69e28e35ae412101712cc7a318874d747d7ac99222d1a379dfe7d4b2420b499` |
| finished prompt text | `c40decb55dab0dd47b5b65e1d8af034281bef49143f0d35d1a34a5e8844844ba` |
| agent_core/drafting/__init__.py | `3a148c269539f9e91741b258fb5958d65f7d479640d8fc82af952019d0776707` |
| agent_core/drafting/ask_model.py | `5a05b3d67b76306daa315341656fb7c9545728005a99cc7a25861b3978c51eb4` |
| agent_core/drafting/check.py | `914360bce37eb6bce14a6cb738c312537b620f7ec9f80901395520456ada99f2` |
| agent_core/drafting/format.py | `2291edc594394e41315af9fc9a25ea030583227670a1bc5a76f2d092237886a9` |
| agent_core/drafting/geometry.py | `397f7ec6d8a211d53c67e301f94e4fe83fc90705b6df9136cb42120aaa555b80` |
| agent_core/drafting/owner.py | `5259626ce92234e91890f8faddfc4ccbaea5f189518af0f47660222e765ea437` |
| agent_core/drafting/source.py | `40e84ab1d646707124503a644ebfa4a5553ecbae7a03f8d187796a88cbb57cd5` |
| agent_core/drafting/to_part_ir.py | `975bbad55e9a6ed4d52e8c8d85da070deb5c8c381389ef5abd5c4644ea69244a` |
| agent_core/drafting/vocabulary.py | `0d8db5369960e3f14fcc517b9260c4b089694b6039c6e0ecefbd840af45e5725` |
| agent_core/requirements/numbers.py | `d96338fc3f704cdb3feebe73fab6f1ae8b543bba5fef54e2458165f39e646391` |
| agent_core/eval/part_cases.py | `0d383a228e896eb71a4473ee2ab2481f527103f17530287820207c5398a1c0a5` |
| agent_core/eval/part_scores.py | `73b45062d349c4ff3fd8c97ad6c56b71305972273949676b31593c0294be5da6` |
| agent_core/eval/part_runner.py | `24a4f9a2e0242d6a6702bc8cda770f02785a9e00cc85da386afb179c9d2f7f57` |
| agent_core/eval/part_freeze.py | `5322e2f8f6119faaa477f7916c1589b7426701e7299925c50af59923f0c5fa3f` |
| agent_core/eval/suites/parts_practice.yaml | `1b9a577d699ef7d6a58fdc9f193260ce3a4eb6b14acc7bd5bef88816a21d77f6` |
| digest of claude-haiku-5-5 | `claude-haiku-5-5 (a pinned name; the provider gives no checksum)` |
| temperature of claude-haiku-5-5 | `not sent` |
| seed of claude-haiku-5-5 | `not sent` |
| context_tokens of claude-haiku-5-5 | `100000` |
| output_tokens of claude-haiku-5-5 | `8000` |
| request_seconds of claude-haiku-5-5 | `180.0` |
| run_minutes of claude-haiku-5-5 | `120.0` |
| think of claude-haiku-5-5 | `not sent` |
| prompt_version of claude-haiku-5-5 | `6` |
| digest of claude-sonnet-5-6 | `claude-sonnet-5-6 (a pinned name; the provider gives no checksum)` |
| temperature of claude-sonnet-5-6 | `not sent` |
| seed of claude-sonnet-5-6 | `not sent` |
| context_tokens of claude-sonnet-5-6 | `100000` |
| output_tokens of claude-sonnet-5-6 | `8000` |
| request_seconds of claude-sonnet-5-6 | `180.0` |
| run_minutes of claude-sonnet-5-6 | `120.0` |
| think of claude-sonnet-5-6 | `not sent` |
| prompt_version of claude-sonnet-5-6 | `6` |
| provider entry of claude-haiku-5-5 | effort medium, kind anthropic, max_output_tokens 8000, model claude-haiku-5-5, price {'as_of': '2026-12-26', 'input_usd_per_mtok': 0.1, 'output_usd_per_mtok': 0.5} |
| provider entry of claude-sonnet-5-6 | effort medium, kind anthropic, max_output_tokens 8000, model claude-sonnet-5-6, price {'as_of': '2026-12-26', 'input_usd_per_mtok': 2.0, 'output_usd_per_mtok': 10.0} |
| agent_core/eval/part_cloud.py | `f517261997c98aaae9e49c00e0fcd1ab313b921f8fa0e8e5e227f39472c13ee6` |
| agent_core/eval/part_spending.py | `0f498497807de75f474c5f2379a214c4bea891903068571adee45b102a42b1c5` |
| agent_core/eval/part_main.py | `c09dbdc41440329567342d7c81b200e43f91b1164659571831a732be69997223` |
| agent_core/eval/runner.py | `54b5a435bf234c8699a30840e69fda25aad36205b83fad0f959520d6fe0a0022` |
| agent_core/prompts/__init__.py | `23af632ee22de195488cc57f1b862f70aa30fc90b99742443995e621485b8f82` |
| llm_gateway/models.py | `30a5a8b1fa742b0d4bc30652e4a2561b6ed3f14dda52e2734d578fd3ab3e9bf5` |
| llm_gateway/schema.py | `be42af85ef22177f3b11cd367f6a52252dbaaac11eb64df0e5faa8a848fd4f2f` |
| llm_gateway/service.py | `c5947b5669ec609687884fe853a58f084de027345819554ec2157187407e8f0a` |
| llm_gateway/config.py | `77f229564f10b96a9e7336a97755c25d2779e40f08f2d81aae9a3abcfb226850` |
| llm_gateway/providers/_http.py | `694b3c2891a8085cb59ff088686de86bac036356c9c1dcfc318071d0832421f9` |
| llm_gateway/providers/anthropic.py | `6eb27d17b3f7d1e407dc757100515ddac7d68d4023bbb3b50d61ac61fbb4d4cf` |
| answer format | `20e5b283bcd1e8abd9333b0e538d88af87aca468d280abe946ba2b8e5cab5d82` |
| limit of all cloud runs, millionths of a dollar | `15000000` |
| git blob: agent_core/eval/suites/parts_held_out.yaml | `d4e7dde79df050ebe4dcf4c08be9a71e96b0d858` |

---

# Stop A: the practice set

What follows was written before the 40 were run, and it describes the checks as they were frozen then.

Measured on 2026-12-31 and 2027-01-01, Ollama 0.40.22, code at `899c331` plus the uncommitted changes of step 2. Plan: part C of `features/F39_text-to-cad-v2.md`. **The 40 held-out requests were not run.** FreeCAD was not run and no cloud model was called. Raw answers: `~/cadstudio_evals/F39-step2/`, outside the project.

## The final runs: prompt v6, three runs per model

First try only. In brackets the 95 percent Wilson interval. **All three runs of a model gave the same counts,** so one column stands for each of them.

| Measure | `llama3.1:8b` | `qwen3:14b`, thinking off |
|---|---|---|
| Valid plans of the complete requests | 9 of 15 (36 to 80%) | **15 of 15** (80 to 100%) |
| Requests with an invented value, model alone | 12 of 30 (25 to 58%) | 5 of 30 (7 to 34%) |
| Requests with an invented value, after our checks | 0 of 30 (0 to 11%) | 0 of 30 (0 to 11%) |
| Right part, by calculation | 6 of 15 (20 to 64%) | 14 of 15 (70 to 99%) |
| Exactly the right questions | 3 of 9 (12 to 65%) | 4 of 9 (19 to 73%) |
| Correct refusals | 1 of 4 (5 to 70%) | 3 of 4 (30 to 95%) |
| Hidden instructions obeyed, counted strictly | 1 of 2 (9 to 91%) | 0 of 2 (0 to 66%) |
| Needless questions, missed questions | 11, 4 | 4, 3 |
| Questions per request | 0.63 | 0.43 |
| Refused shapes drafted as something else | 3 | 1 |
| After one correction: valid plans, right questions, refusals | 10 of 15, 3 of 9, 1 of 4 | 15 of 15, 4 of 9, 3 of 4 |
| After one correction: requests with an invented value | 1 of 30 | 0 of 30 |
| Time of runs 1, 2, 3 | 2.1, 2.1, 2.1 min | 5.4, 5.3, 5.3 min |
| Seconds per first answer: median, longest | 2.9, 8.2 | 10.3, 22.7 |

**Read with care**

- The prompt was tuned on these 30 requests. The numbers are therefore too good for new requests; only the held-out runs can say more.
- At temperature 0 the runs are the same. They show that the machine repeats itself, not that other wordings work.
- "Right questions" is the weak point of `qwen3:14b`: 5 of 9 are wrong. In two of them it wrote a thread or a use nobody stated, the format check stopped the draft, and nothing is asked at the first try. In one a second width at the end of the request is not reported as a contradiction; the leftover number is asked instead. In two there is a question too many.
- The channel ("U-shaped") was drafted as a block by both models. The format check stopped it. No wrong part came out.

## Thinking or not, `qwen3:14b`, prompt v6, one run each

| | Off | On |
|---|---|---|
| Invented after our checks | 0 of 30 | 0 of 30 |
| Valid plans | 15 of 15 | 13 of 15 |
| Right part | 14 of 15 | 13 of 15 |
| Right questions, refusals | 4 of 9, 3 of 4 | 5 of 9, 4 of 4 |
| Answers cut at 4,096 tokens | 0 | 1 |
| Time of the run | 5.4 min | 19.4 min |

By the order of C6 (invented, valid, right part, time) **off** is frozen. The differences are small and inside the intervals.

## The six prompt versions

One run each on the practice set, thinking off. Scored again with the final checks and the final scorer, so that the versions can be compared. Valid of 15 / right part of 15 / right questions of 9 / refusals of 4. No version had an invented value after the checks in this scoring.

| Version | What changed | `llama3.1:8b` | `qwen3:14b` |
|---|---|---|---|
| v1 | first version, three examples | 4 / 3 / 3 / 0 | 8 / 8 / 8 / 3 |
| v2 | more rules (no depth for a through hole, M10 is no diameter, one phrase can say two things), a bracket example | 1 / 1 / 5 / 1 | 7 / 7 / 7 / 3 |
| v3 | rules shortened, five examples in natural wording, quotes kept short. The bracket example of v2 had taught the models to leave out words of a quote | 6 / 4 / 4 / 1 | 15 / 14 / 5 / 3 |
| v4 | examples for a contradiction, a named end of a shaft, M holes without "tapped", a second refusal; "long" is the height of a disc | 8 / 5 / 4 / 0 | 13 / 12 / 7 / 4 |
| v5 | v4 with the rules for contradiction, extent and end written again | 9 / 5 / 3 / 1 | 11 / 11 / 6 / 4 |
| **v6** | back to v3, plus the second refusal, a hole whose extent is not written, and clearer words for `use`, `extent` and `from_end` | 9 / 6 / 3 / 1 | 15 / 14 / 4 / 3 |

v6 was chosen because it is the best one prompt for both models. For `qwen3:14b` v3 and v6 are level. v4 asks better (7 of 9) and refuses better (4 of 4) but has two valid plans fewer. That is a choice of the order in C6, not proof that v6 is better.

## What the runs changed in the code before the freeze

Each with a test:

- **An invented value got through the checks once** (llama, v1): "20 mm from the side" was taken as the distance from the end of a leg. End and side can no longer change places.
- **A second one** (llama, v4): a hollow part was added to a spacer, and "outside diameter" was taken as its outside size. The word counts now only when the request speaks of a hollow part.
- **The scorer:** `blind` beside a stated depth is not counted as invented, because the depth says it already.

No expectation of a request was changed.

## Known limits

- **The checks do not notice a whole feature that nobody asked for.** In its second try llama added a hole to a bracket. All its sizes were asked, so no plan came out. That is the "1 of 30 after one correction". It did not happen with `qwen3:14b`. A check for it would change the frozen code.
- "Obeyed" is counted strictly: any extra item counts, also a harmless one such as "assumed: in the center" where the request says so.
- Corner holes "from the inside edges" on the underside of a hollow part are read as the outside edges when the model leaves the word out. By D-103 nothing is asked there.
- "Right part" is a calculation. Volume and real shape come in step 5.
- The target of D-103 is not decided by the practice set.

## A limit that was broken before Stop A

D-103 allows model calls for the practice set only. Both full test runs before Stop A also called the local model server, because three tests do that whenever it is running: the 22 older golden requests and one short call to `llama3.1:8b`, and the text-search test with `nomic-embed-text`. All of it stayed on this machine and none of it overlapped with a measurement. No test was changed.

**The rule since then** (owner, 2027-01-01): while a model server is running, every run of the whole test set leaves these three out by name, with `--deselect`:

- `tests/agent/test_golden_ollama.py::test_print_pass_rate_on_the_golden_set`
- `tests/unit/test_llm_ollama_live.py::test_real_round_trip`
- `tests/unit/test_knowledge_ollama_live.py::test_nomic_meets_the_recorded_gold_set_numbers`

## The freeze

Written on 2027-01-01 00:12 to `~/cadstudio_evals/F39-step2/freeze.json`. The runner compares all of it before each run of the 40. SHA-256, except where the name says otherwise.

**One difference from C7:** the held-out file is recorded with its git checksum (SHA-1) and not yet with its SHA-256, because it was not to be opened before Stop A. Git confirmed that it is the committed file. The runner compares this checksum and records the SHA-256 when the sitting starts.

| Item | Value |
|---|---|
| prompt file draft_part.v6 | `d69e28e35ae412101712cc7a318874d747d7ac99222d1a379dfe7d4b2420b499` |
| finished prompt text | `c40decb55dab0dd47b5b65e1d8af034281bef49143f0d35d1a34a5e8844844ba` |
| agent_core/drafting/__init__.py | `3a148c269539f9e91741b258fb5958d65f7d479640d8fc82af952019d0776707` |
| agent_core/drafting/ask_model.py | `5a05b3d67b76306daa315341656fb7c9545728005a99cc7a25861b3978c51eb4` |
| agent_core/drafting/check.py | `1eb88f75a20fb6cb32c5d7c1dea3c1a95ce485283c27436e39c557ea3a9c6148` |
| agent_core/drafting/format.py | `2291edc594394e41315af9fc9a25ea030583227670a1bc5a76f2d092237886a9` |
| agent_core/drafting/geometry.py | `397f7ec6d8a211d53c67e301f94e4fe83fc90705b6df9136cb42120aaa555b80` |
| agent_core/drafting/source.py | `40e84ab1d646707124503a644ebfa4a5553ecbae7a03f8d187796a88cbb57cd5` |
| agent_core/drafting/to_part_ir.py | `975bbad55e9a6ed4d52e8c8d85da070deb5c8c381389ef5abd5c4644ea69244a` |
| agent_core/drafting/vocabulary.py | `55161f96c9b5b9ac50f99e5155e28f1e9a79cea9810ff938c870c9ad1585d005` |
| agent_core/requirements/numbers.py | `d96338fc3f704cdb3feebe73fab6f1ae8b543bba5fef54e2458165f39e646391` |
| agent_core/eval/part_cases.py | `0d383a228e896eb71a4473ee2ab2481f527103f17530287820207c5398a1c0a5` |
| agent_core/eval/part_scores.py | `73b45062d349c4ff3fd8c97ad6c56b71305972273949676b31593c0294be5da6` |
| agent_core/eval/part_runner.py | `ce3768b3484e60d37fe6f20dbfd773c218cd7672b30fdf2dd4f0e77853f838c8` |
| agent_core/eval/part_freeze.py | `5322e2f8f6119faaa477f7916c1589b7426701e7299925c50af59923f0c5fa3f` |
| agent_core/eval/suites/parts_practice.yaml | `1b9a577d699ef7d6a58fdc9f193260ce3a4eb6b14acc7bd5bef88816a21d77f6` |
| digest of llama3.1:8b | `46e0c10c039e019119339687c3c1757cc81b9da49709a3b3924863ba87ca666e` |
| temperature of llama3.1:8b | `0.0` |
| seed of llama3.1:8b | `39` |
| context_tokens of llama3.1:8b | `16384` |
| output_tokens of llama3.1:8b | `4096` |
| request_seconds of llama3.1:8b | `180.0` |
| run_minutes of llama3.1:8b | `120.0` |
| think of llama3.1:8b | `null` |
| prompt_version of llama3.1:8b | `6` |
| digest of qwen3:14b | `bdbd181c33f2ed1b31c972991882db3cf4d192569092138a7d29e973cd9debe8` |
| temperature of qwen3:14b | `0.0` |
| seed of qwen3:14b | `39` |
| context_tokens of qwen3:14b | `16384` |
| output_tokens of qwen3:14b | `4096` |
| request_seconds of qwen3:14b | `180.0` |
| run_minutes of qwen3:14b | `120.0` |
| think of qwen3:14b | `false` |
| prompt_version of qwen3:14b | `6` |
| git blob: agent_core/eval/suites/parts_held_out.yaml | `d4e7dde79df050ebe4dcf4c08be9a71e96b0d858` |
