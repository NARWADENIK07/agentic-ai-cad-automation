# F26 retrieval evaluation

Generated 2026-12-15 by `python scripts/f26_retrieval_eval.py` on Linux 7.0.0-48-generic, Python 3.14.4.

Gold set: 3 synthetic documents (`tests/fixtures/knowledge`), 10 questions (7 `plain` share words with the answer, 3 `paraphrase` share almost none), 3 `negative` questions with no answer. The questions were written before any embedder was measured and were not changed afterwards. A question is found when a returned passage contains its expected phrase. **This is a small synthetic check, not a measure of quality on real standards.**

| Embedder | Passages | Top 1 | Top 3 | Plain top 1 / top 3 | Paraphrase top 1 / top 3 | Median query ms | Index s |
|---|---|---|---|---|---|---|---|
| `hashing-1024-v2` | 12 | 5/10 | 8/10 | 4/7 / 7/7 | 1/3 / 1/3 | 0.6 | 0.0 |
| `ollama:nomic-embed-text` | 12 | 8/10 | 8/10 | 7/7 / 7/7 | 1/3 / 1/3 | 13.3 | 0.14 |

## Similarity scores and the hint floor

The clarification hint floor (`AgentDeps.hint_floor`, now 0.2) hides passages below it. Lowest score of a found answer, and highest top score of any question that has no answer:

| Embedder | Lowest score of an answer that was found in the top 10 | Highest top score of a no-answer question |
|---|---|---|
| `hashing-1024-v2` | 0.0507 | 0.1643 |
| `ollama:nomic-embed-text` | 0.5042 | 0.5651 |

### Floor sweep

A passage is *useful* when it is the right passage ranked first, and *noise* when the top passage is wrong or the question has no answer. For each floor: useful passages still shown / noise still shown.

| Embedder | floor 0.1 | floor 0.2 | floor 0.4 | floor 0.5 | floor 0.6 | floor 0.7 |
|---|---|---|---|---|---|---|
| `hashing-1024-v2` | 5/5 / 6/8 | 3/5 / 1/8 | 0/5 / 0/8 | 0/5 / 0/8 | 0/5 / 0/8 | 0/5 / 0/8 |
| `ollama:nomic-embed-text` | 8/8 / 5/5 | 8/8 / 5/5 | 8/8 / 5/5 | 8/8 / 4/5 | 7/8 / 2/5 | 5/8 / 0/5 |

The floors in use are 0.2 for `hashing` and 0.6 for `nomic-embed-text` (`hint_floor` on the embedder). No floor separates useful from noise cleanly, so hints stay display-only, cited and labelled as reference text.

## Per question: `hashing-1024-v2`

| id | kind | rank of answer | top score | answer score | best other |
|---|---|---|---|---|---|
| q01 | plain | 2 | 0.3531 | 0.3477 | 0.3531 |
| q02 | plain | 2 | 0.1323 | 0.0996 | 0.1323 |
| q03 | plain | 1 | 0.173 | 0.173 | 0.1431 |
| q04 | plain | 1 | 0.3325 | 0.3325 | 0.1815 |
| q05 | plain | 1 | 0.3482 | 0.3482 | 0.2253 |
| q06 | plain | 1 | 0.2362 | 0.2362 | 0.1034 |
| q07 | plain | 3 | 0.0583 | 0.0532 | 0.0583 |
| q08 | paraphrase | 1 | 0.1238 | 0.1238 | 0.1197 |
| q09 | paraphrase | 6 | 0.1798 | 0.0591 | 0.1798 |
| q10 | paraphrase | 4 | 0.143 | 0.0507 | 0.143 |
| n01 | negative | - | 0.0692 | - | - |
| n02 | negative | - | 0.1643 | - | - |
| n03 | negative | - | 0.1625 | - | - |

## Per question: `ollama:nomic-embed-text`

| id | kind | rank of answer | top score | answer score | best other |
|---|---|---|---|---|---|
| q01 | plain | 1 | 0.7458 | 0.7458 | 0.6378 |
| q02 | plain | 1 | 0.7438 | 0.7438 | 0.6349 |
| q03 | plain | 1 | 0.688 | 0.688 | 0.6835 |
| q04 | plain | 1 | 0.7303 | 0.7303 | 0.6269 |
| q05 | plain | 1 | 0.7205 | 0.7205 | 0.6943 |
| q06 | plain | 1 | 0.8348 | 0.8348 | 0.5737 |
| q07 | plain | 1 | 0.5042 | 0.5042 | 0.4767 |
| q08 | paraphrase | 1 | 0.6641 | 0.6641 | 0.6439 |
| q09 | paraphrase | 5 | 0.6298 | 0.5925 | 0.6298 |
| q10 | paraphrase | 7 | 0.6648 | 0.5781 | 0.6648 |
| n01 | negative | - | 0.5295 | - | - |
| n02 | negative | - | 0.4573 | - | - |
| n03 | negative | - | 0.5651 | - | - |

BGE-M3 was not measured (not installed; about 1.2 GB to pull).
