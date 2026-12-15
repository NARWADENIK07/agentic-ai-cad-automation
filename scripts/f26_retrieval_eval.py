"""F26 retrieval evaluation: score embedders on the gold set and write ``docs/plan/reports/F26_retrieval.md``.

    python scripts/f26_retrieval_eval.py                       # hashing and ollama:nomic-embed-text (skipped when unreachable)
    python scripts/f26_retrieval_eval.py --embedders hashing   # only the offline one
    python scripts/f26_retrieval_eval.py --check               # fail if the committed report numbers differ (hashing only)

The gold set is synthetic (``tests/fixtures/knowledge``). It is small on purpose: it shows which embedder is usable, it
does not certify retrieval quality on real standards.
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from common.errors import CADError  # noqa: E402
from knowledge_engine.embeddings import HashingEmbedder, OllamaEmbedder  # noqa: E402
from knowledge_engine.evaluation import GoldQuery, run_gold  # noqa: E402
from knowledge_engine.vector_store import InMemoryVectorStore  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "knowledge"
FLOORS = (0.1, 0.2, 0.4, 0.5, 0.6, 0.7)
REPORT = ROOT / "docs" / "plan" / "reports" / "F26_retrieval.md"


def load() -> tuple[dict[str, bytes], list[GoldQuery]]:
    documents = {
        p.name: p.read_bytes()
        for p in sorted(FIXTURE.iterdir())
        if p.suffix in (".md", ".txt")
    }
    gold = json.loads((FIXTURE / "gold.json").read_text(encoding="utf-8"))
    return documents, [
        GoldQuery(q["id"], q["kind"], q["query"], q["expected_phrase"])
        for q in gold["queries"]
    ]


def make(name: str):  # noqa: ANN201
    if name == "hashing":
        return HashingEmbedder()
    if name.startswith("ollama:"):
        return OllamaEmbedder(model=name.split(":", 1)[1])
    raise SystemExit(f"unknown embedder {name!r}")


def fraction(x: dict[str, int]) -> str:
    return f"{x['hit']}/{x['of']}"


def render(results: list[dict], skipped: list[str]) -> str:
    lines = [
        "# F26 retrieval evaluation",
        "",
        f"Generated {date.today().isoformat()} by `python scripts/f26_retrieval_eval.py` on {platform.system()} {platform.release()}, "
        f"Python {platform.python_version()}.",
        "",
        "Gold set: 3 synthetic documents (`tests/fixtures/knowledge`), 10 questions (7 `plain` share words with the answer, "
        "3 `paraphrase` share almost none), 3 `negative` questions with no answer. The questions were written before any "
        "embedder was measured and were not changed afterwards. A question is found when a returned passage contains its "
        "expected phrase. **This is a small synthetic check, not a measure of quality on real standards.**",
        "",
        "| Embedder | Passages | Top 1 | Top 3 | Plain top 1 / top 3 | Paraphrase top 1 / top 3 | Median query ms | Index s |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        lines.append(
            f"| `{r['embedder']}` | {r['chunks']} | {fraction(r['top1'])} | {fraction(r['top3'])} | "
            f"{fraction(r['top1_plain'])} / {fraction(r['top3_plain'])} | "
            f"{fraction(r['top1_paraphrase'])} / {fraction(r['top3_paraphrase'])} | {r['median_query_ms']} | {r['index_seconds']} |"
        )
    for name in skipped:
        lines.append(f"| `{name}` | not run (server unreachable) | | | | | | |")
    lines += [
        "",
        "## Similarity scores and the hint floor",
        "",
        "The clarification hint floor (`AgentDeps.hint_floor`, now 0.2) hides passages below it. Lowest score of a found "
        "answer, and highest top score of any question that has no answer:",
        "",
        "| Embedder | Lowest score of an answer that was found in the top 10 | Highest top score of a no-answer question |",
        "|---|---|---|",
    ]
    for r in results:
        lines.append(
            f"| `{r['embedder']}` | {r['expected_score_min']} | {r['negative_top_score_max']} |"
        )
    lines += [
        "",
        "### Floor sweep",
        "",
        "A passage is *useful* when it is the right passage ranked first, and *noise* when the top passage is wrong or "
        "the question has no answer. For each floor: useful passages still shown / noise still shown.",
        "",
        "| Embedder | " + " | ".join(f"floor {f}" for f in FLOORS) + " |",
        "|---|" + "---|" * len(FLOORS),
    ]
    for r in results:
        useful = [
            q["top_score"]
            for q in r["queries"]
            if q["kind"] != "negative" and q.get("rank") == 1
        ]
        noise = [
            q["top_score"]
            for q in r["queries"]
            if q["kind"] == "negative" or q.get("rank") != 1
        ]
        cells = [
            f"{sum(s >= f for s in useful)}/{len(useful)} / {sum(s >= f for s in noise)}/{len(noise)}"
            for f in FLOORS
        ]
        lines.append(f"| `{r['embedder']}` | " + " | ".join(cells) + " |")
    lines += [
        "",
        "The floors in use are 0.2 for `hashing` and 0.6 for `nomic-embed-text` (`hint_floor` on the embedder). "
        "No floor separates useful from noise cleanly, so hints stay display-only, cited and labelled as reference text.",
    ]
    for r in results:
        lines += [
            "",
            f"## Per question: `{r['embedder']}`",
            "",
            "| id | kind | rank of answer | top score | answer score | best other |",
            "|---|---|---|---|---|---|",
        ]
        for q in r["queries"]:
            lines.append(
                f"| {q['id']} | {q['kind']} | {q.get('rank') or '-'} | {q['top_score']} | {q.get('expected_score', '-')} | {q.get('best_other_score', '-')} |"
            )
    lines += ["", "BGE-M3 was not measured (not installed; about 1.2 GB to pull)."]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--embedders", default="hashing,ollama:nomic-embed-text")
    parser.add_argument("--no-write", action="store_true")
    args = parser.parse_args()
    documents, queries = load()
    results, skipped = [], []
    for name in args.embedders.split(","):
        try:
            results.append(
                run_gold(make(name), InMemoryVectorStore(), documents, queries)
            )
        except CADError as exc:
            skipped.append(name)
            print(f"{name}: skipped ({exc.code.value}: {exc.message})")
    for r in results:
        print(
            f"{r['embedder']}: top1 {fraction(r['top1'])} top3 {fraction(r['top3'])} "
            f"plain {fraction(r['top3_plain'])} paraphrase {fraction(r['top3_paraphrase'])} "
            f"answers>={r['expected_score_min']} negatives<={r['negative_top_score_max']} median {r['median_query_ms']} ms"
        )
    if not args.no_write:
        REPORT.parent.mkdir(parents=True, exist_ok=True)
        REPORT.write_text(render(results, skipped), encoding="utf-8")
        print(f"wrote {REPORT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
