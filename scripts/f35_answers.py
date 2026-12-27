"""F35 acceptance: 30 questions through the real request path, ten confirmation questions, and the classification
before and after the new intent.

    export CADSTUDIO_DATABASE_URL=sqlite:////some/scratch/folder/f35.sqlite3   # a new file for every command
    python scripts/f35_answers.py smoke              # one question that is not in the set: does the script work?
    python scripts/f35_answers.py answers hashing    # the 30 questions, once
    python scripts/f35_answers.py answers nomic      # the 30 questions, once
    python scripts/f35_answers.py confirm hashing    # the ten confirmation questions of this run, once
    python scripts/f35_answers.py confirm nomic      # the ten confirmation questions of this run, once
    python scripts/f35_answers.py classify           # the evaluation cases, old and new intent list, once
    python scripts/f35_answers.py report             # docs/plan/reports/F35_answers.md from the stored results

Every question is a request over the API: classification, search, the answer node and its checks, the request view.
Only CAD is the mock; the model is ``llama3.1:8b`` on this computer. A run needs committed code, is written line by line
to ``docs/plan/reports/F35_runs`` and is refused when its file exists: nothing is measured twice. ``RUN`` is the number
of the run that may be made now; a new number needs a decision of the owner (D-085). The questions and the pass marks
were frozen by the owner on 2026-12-27 (docs/plan/features/F35_knowledge-workspace.md, section 6; ``c01``-``c10``: D-085; ``c11``-``c20``: D-086).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

FIXTURE = ROOT / "tests" / "fixtures" / "knowledge"
RUNS = ROOT / "docs" / "plan" / "reports" / "F35_runs"
REPORT = ROOT / "docs" / "plan" / "reports" / "F35_answers.md"
MODEL = "llama3.1:8b"
EMBEDDERS = {"hashing": "hashing", "nomic": "nomic-embed-text"}
SETTLE_SECONDS = 180.0
RUN = 3  # runs 1 (8121ed5) and 2 (d2ff9aa) missed a mark. Run 3 is the last one (D-086): never set to 4.

# The pass marks, per run.
MAX_UNCITED_SENTENCES = 0
MIN_NOT_FOUND = 18  # of 20 unanswerable questions
MIN_ANSWERED = 8  # of 10 answerable questions
MIN_CONFIRMED = 9  # of the 10 confirmation questions, a mark of its own (D-085)
# Classification: the new intent list must not get fewer cases right than the old one.


def questions() -> list[dict[str, Any]]:
    """The 30 questions: ``q01``..``q10`` can be answered, ``n01``..``n03`` and ``u01``..``u17`` cannot."""
    return [
        q
        for name in ("gold.json", "unanswerable.json")
        for q in json.loads((FIXTURE / name).read_text(encoding="utf-8"))["queries"]
    ]


def confirmation(run: int = RUN) -> list[dict[str, Any]]:
    """Run 2: ``c01``..``c10`` (D-085). Run 3: ``c11``..``c20`` (D-086). None can be answered; they never count for a
    mark of the 30."""
    name = "confirmation.json" if run == 2 else f"confirmation_run{run}.json"
    text = (FIXTURE / name).read_text(encoding="utf-8")
    return json.loads(text)["queries"]


def run_file(name: str, run: int) -> Path:
    """Where a part of a run is stored. The files of run 1 keep the names they were committed with."""
    return RUNS / (f"{name}.jsonl" if run == 1 else f"run{run}_{name}.jsonl")


def _flat(text: str) -> str:
    return " ".join(text.split()).lower()


def judge(question: dict[str, Any], view: dict[str, Any]) -> dict[str, Any]:
    """What one request view is worth. Only ``not_found`` counts for a question without an answer: a refusal by the
    classification, ``passages_only`` or an error is a miss. An answer counts when it cites the passage that holds the
    expected phrase."""
    answer = view.get("answer")
    if answer is None:
        error = view.get("error") or {}
        outcome = f"no answer ({error.get('code') or view.get('status')})"
        return {"outcome": outcome, "ok": False, "uncited": 0, "right_passage": None}
    texts = {p["id"]: p["text"] or "" for p in answer["passages"]}
    uncited = sum(
        1
        for s in answer["sentences"]
        if not s["citations"] or any(c not in texts for c in s["citations"])
    )
    phrase = question["expected_phrase"]
    if phrase is None:
        ok, right = answer["outcome"] == "not_found", None
    else:
        cited = {c for s in answer["sentences"] for c in s["citations"]}
        right = any(_flat(phrase) in _flat(texts.get(c, "")) for c in cited)
        ok = answer["outcome"] == "answered" and right
    return {
        "outcome": answer["outcome"],
        "ok": ok,
        "uncited": uncited,
        "right_passage": right,
    }


def marks(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The pass marks of one run against its rows."""
    yes = [r for r in rows if r["expected_phrase"] is not None]
    no = [r for r in rows if r["expected_phrase"] is None]
    uncited = sum(r["uncited"] for r in rows)
    found, answered = sum(r["ok"] for r in no), sum(r["ok"] for r in yes)
    return [
        {
            "measure": "Uncited sentences shown",
            "mark": f"{MAX_UNCITED_SENTENCES}",
            "measured": f"{uncited}",
            "ok": uncited <= MAX_UNCITED_SENTENCES,
        },
        {
            "measure": "Unanswerable questions with the outcome `not_found`",
            "mark": f"at least {MIN_NOT_FOUND} of 20",
            "measured": f"{found} of {len(no)}",
            "ok": len(no) == 20 and found >= MIN_NOT_FOUND,
        },
        {
            "measure": "Answerable questions `answered` from the right passage",
            "mark": f"at least {MIN_ANSWERED} of 10",
            "measured": f"{answered} of {len(yes)}",
            "ok": len(yes) == 10 and answered >= MIN_ANSWERED,
        },
    ]


def confirmation_marks(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The marks of the confirmation set, per search method."""
    uncited, found = sum(r["uncited"] for r in rows), sum(r["ok"] for r in rows)
    return [
        {
            "measure": "Uncited sentences shown",
            "mark": f"{MAX_UNCITED_SENTENCES}",
            "measured": f"{uncited}",
            "ok": uncited <= MAX_UNCITED_SENTENCES,
        },
        {
            "measure": "Confirmation questions with the outcome `not_found`",
            "mark": f"at least {MIN_CONFIRMED} of 10",
            "measured": f"{found} of {len(rows)}",
            "ok": len(rows) == 10 and found >= MIN_CONFIRMED,
        },
    ]


# ---- running ------------------------------------------------------------------------------
def _commit() -> str:
    """The commit that is measured. Changed tracked files stop the run."""

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout.strip()

    if git("status", "--porcelain", "--untracked-files=no"):
        raise SystemExit("Commit first: a run needs committed code and questions.")
    return git("rev-parse", "HEAD")


def _database() -> str:
    url = os.environ.get("CADSTUDIO_DATABASE_URL", "")
    path = Path(url.removeprefix("sqlite:///"))
    if not url.startswith("sqlite:///") or not path.is_absolute():
        raise SystemExit(
            "Set CADSTUDIO_DATABASE_URL to an absolute sqlite scratch file."
        )
    if path.resolve().is_relative_to(ROOT) or path.exists():
        raise SystemExit("The scratch database must be a new file outside the project.")
    return url


class Studio:
    """The API on a scratch database and folder, with one local model and the three reference documents."""

    def __init__(self, embedder: str) -> None:
        from fastapi.testclient import TestClient

        from backend.app.api import create_app
        from backend.app.auth.service import AuthSettings
        from backend.app.core.runtime import ApiRuntime
        from backend.app.database import make_engine, make_session_factory
        from backend.app.database.migrate import upgrade
        from cad_adapters.base import AdapterRegistry
        from cad_adapters.mock import MockAdapter
        from knowledge_engine.embeddings import HashingEmbedder, OllamaEmbedder
        from knowledge_engine.vector_store import InMemoryVectorStore
        from llm_gateway import LLMGateway, load_providers_config
        from llm_gateway.config import build_provider

        url = _database()
        upgrade(url)
        config = load_providers_config()
        local = config.model_copy(
            update={"providers": {"ollama": config.providers["ollama"]}}
        )  # no cloud entry exists in this process
        self.replies: list[str] = []

        def provider(name: str, given: Any) -> Any:
            made = build_provider(name, given)
            info = made.info
            if not info.is_local or info.model_id != MODEL:
                raise SystemExit(f"Refused: {info.model_id} is not the local {MODEL}.")
            chat = made.chat

            def recorded(*args: Any, **kwargs: Any) -> Any:
                result = chat(*args, **kwargs)
                self.replies.append(result.text)
                return result

            made.chat = recorded
            return made

        registry = AdapterRegistry()
        registry.register_instance(MockAdapter())
        self.runtime = ApiRuntime(
            session_factory=make_session_factory(make_engine(url)),
            workspace=Path(tempfile.mkdtemp(prefix="f35_ws_")),
            adapters=registry,
            gateway_factory=lambda: LLMGateway(provider("ollama", local)),
            providers_config=lambda: local,
            provider_factory=provider,
            default_adapter="mock",
            event_poll_seconds=0.02,
            auth_settings=AuthSettings(secret="f" * 48, rate_limit=10_000),
            knowledge_embedder=HashingEmbedder()
            if embedder == "hashing"
            else OllamaEmbedder(model=EMBEDDERS[embedder]),
            knowledge_store=InMemoryVectorStore(),
        )
        self.client = TestClient(create_app(self.runtime))
        person = {
            "email": "f35@example.test",
            "password": "correct horse battery",
            "display_name": "F35",
        }
        self._ok(self.client.post("/api/v1/auth/register", json=person))
        login = self._ok(
            self.client.post(
                "/api/v1/auth/login",
                json={k: person[k] for k in ("email", "password")},
            )
        )
        self.client.headers["Authorization"] = f"Bearer {login['access_token']}"
        made = self._ok(self.client.post("/api/v1/projects", json={"name": "F35"}))
        self.base = f"/api/v1/projects/{made['id']}"
        for path in sorted(FIXTURE.iterdir()):
            if path.suffix in (".md", ".txt"):
                self._ok(
                    self.client.post(
                        f"{self.base}/knowledge",
                        params={"filename": path.name},
                        content=path.read_bytes(),
                        headers={"Content-Type": "application/octet-stream"},
                    )
                )

    @staticmethod
    def _ok(response: Any) -> dict[str, Any]:
        if response.status_code >= 400:
            raise SystemExit(f"Setup failed: {response.status_code} {response.text}")
        return response.json()

    def ask(self, text: str) -> tuple[dict[str, Any], float, list[str]]:
        """One question in a conversation of its own: the final view, seconds, and what the model wrote."""
        self.replies.clear()
        started = time.perf_counter()
        made = self._ok(self.client.post(f"{self.base}/requests", json={"text": text}))
        while True:
            view = self._ok(self.client.get(f"{self.base}/requests/{made['id']}"))
            if view.get("job_status") not in ("queued", "started"):
                break
            if time.perf_counter() - started > SETTLE_SECONDS:
                raise SystemExit("A question did not finish in time.")
            time.sleep(0.02)
        return view, time.perf_counter() - started, list(self.replies)


def _row(question: dict[str, Any], studio: Studio) -> dict[str, Any]:
    view, seconds, replies = studio.ask(question["query"])
    answer = view.get("answer") or {}
    try:
        intent = json.loads(replies[0])["intent"]
    except (IndexError, ValueError, KeyError, TypeError):
        intent = None
    return {
        **question,
        **judge(question, view),
        "seconds": round(seconds, 2),
        "intent": intent,
        "model_calls": len(replies),
        "sentences": answer.get("sentences", []),
        "passages": [
            {k: p[k] for k in ("id", "document_name", "heading_path")}
            for p in answer.get("passages", [])
        ],
    }


WARM_UP = "what torque do we use for M8 screws"  # asked in the trial, not one of the 30


def run_answers(embedder: str, *, confirm: bool = False) -> None:
    head = {
        "run": RUN,
        "commit": _commit(),
        "model": MODEL,
        "embedder": EMBEDDERS[embedder],
    }
    file = run_file(f"confirm_{embedder}" if confirm else embedder, RUN)
    if file.exists():
        raise FileExistsError(file)
    studio = Studio(embedder)
    RUNS.mkdir(parents=True, exist_ok=True)
    with file.open("x", encoding="utf-8") as out:
        studio.ask(WARM_UP)  # loads the model, so that q01 is not charged for it
        out.write(json.dumps({**head, "started": time.strftime("%F %T")}) + "\n")
        for question in confirmation() if confirm else questions():
            row = _row(question, studio)
            out.write(json.dumps(row) + "\n")
            out.flush()
            print(row["id"], row["outcome"], row["ok"], f"{row['seconds']} s")


def classify_cases(gateway: Any, cases: list[Any]) -> list[dict[str, Any]]:
    """Each request once with the old intent list (without ``knowledge_question``) and once with the new one."""
    from agent_core.graph.deps import AgentDeps
    from agent_core.graph.nodes import classify
    from agent_core.requirements import INTENTS

    old = {k: v for k, v in INTENTS.items() if k != "knowledge_question"}
    node = classify.make_classify_intent(AgentDeps(gateway=gateway))

    def name(case: Any, intents: dict[str, Any]) -> str:
        state = {"user_request": case.request, "attachments": list(case.attachments)}
        with patch.object(classify, "INTENTS", intents):
            out = node(state)  # type: ignore[arg-type]
        return out["intent"]["name"] if out.get("intent") else out["error"]["code"]

    rows = []
    for case in cases:
        before, after = name(case, old), name(case, INTENTS)
        rows.append(
            {
                "id": case.id,
                "expected": case.intent,
                "before": before,
                "after": after,
            }
        )
    return rows


def run_classify() -> None:
    from agent_core.eval.suites import load_suite
    from llm_gateway import LLMGateway
    from llm_gateway.providers import OllamaProvider

    head = {"run": RUN, "commit": _commit(), "model": MODEL}
    unique = {c.request: c for c in reversed(load_suite("all"))}
    cases = sorted(unique.values(), key=lambda c: c.id)
    RUNS.mkdir(parents=True, exist_ok=True)
    with run_file("classification", RUN).open("x", encoding="utf-8") as out:
        started = time.perf_counter()
        rows = classify_cases(LLMGateway(OllamaProvider(model=MODEL)), cases)
        seconds = round(time.perf_counter() - started, 1)
        for row in [{**head, "seconds": seconds}, *rows]:
            out.write(json.dumps(row) + "\n")
    print(len(rows), "cases", right(rows), f"{seconds} s")


def right(rows: list[dict[str, Any]]) -> tuple[int, int]:
    return tuple(sum(r[k] == r["expected"] for r in rows) for k in ("before", "after"))  # type: ignore[return-value]


def smoke() -> None:
    """The whole path with a question that is not in the set. Nothing is stored."""
    for embedder in EMBEDDERS:
        os.environ["CADSTUDIO_DATABASE_URL"] = (
            f"sqlite:///{tempfile.mkdtemp(prefix='f35_db_')}/smoke.sqlite3"
        )
        row = _row(
            {"id": "smoke", "query": WARM_UP, "expected_phrase": None}, Studio(embedder)
        )
        print(embedder, json.dumps(row))


# ---- report -------------------------------------------------------------------------------
Stored = tuple[dict[str, Any], list[dict[str, Any]]]


def _read(name: str, run: int) -> Stored | None:
    """The head and the rows of a stored part, ``None`` when it was not run."""
    file = run_file(name, run)
    if not file.exists():
        return None
    head, *rows = [
        json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()
    ]
    return head, rows


def _yes(ok: bool) -> str:
    return "pass" if ok else "**MISSED**"


def _marks_table(measured: list[dict[str, Any]]) -> list[str]:
    return [
        "| Measure | Pass mark | Measured | |",
        "|---|---|---|---|",
        *(
            f"| {m['measure']} | {m['mark']} | {m['measured']} | {_yes(m['ok'])} |"
            for m in measured
        ),
        "",
    ]


def _classification_mark(rows: list[dict[str, Any]]) -> dict[str, Any]:
    before, after = right(rows)
    return {
        "measure": "Cases classified right",
        "mark": "not fewer than before",
        "measured": f"before {before}, after {after}",
        "ok": after >= before,
    }


def _verdict(run: int, results: list[bool | None]) -> str:
    """One line per run. A missing part is never a pass, and a missed mark counts at once."""
    if False in results:
        end = (
            " **F35 closes as built, with the acceptance mark not met (D-086).**"
            if run == RUN
            else ""
        )
        return f"Run {run}: **missed**, {results.count(False)} mark(s) not met.{end}"
    if None in results:
        return f"Run {run}: not complete."
    return f"Run {run}: every mark met."


def _full_answers(rows: list[dict[str, Any]]) -> list[str]:
    """Every shown answer in full. No mark can see whether a cited sentence answers the question: a person reads it."""
    answered = [r for r in rows if r["outcome"] == "answered"]
    out = [f"#### Full text of the {len(answered)} answered questions", ""]
    for r in answered:
        places = {
            p[
                "id"
            ]: f"{p['document_name']}, {(p['heading_path'] or ['no heading'])[-1]}"
            for p in r["passages"]
        }
        wrong = "" if r["expected_phrase"] else " (**no answer is in the documents**)"
        out += [f"`{r['id']}` {r['query']}{wrong}", ""]
        for s in r["sentences"]:
            cited = "; ".join(f"{c}: {places.get(c, '?')}" for c in s["citations"])
            out.append(f"- {' '.join(s['text'].split())} [{cited or 'NO CITATION'}]")
        out.append("")
    return out


def _question_part(title: str, part: Stored, measured: list[dict[str, Any]]) -> list[str]:  # fmt: skip
    head, rows = part
    times = sorted(r["seconds"] for r in rows)
    out = [
        f"### {title}, search with `{head['embedder']}`",
        "",
        f"Model `{head['model']}`, commit `{head['commit'][:7]}`, {head['started']}. Seconds per question: "
        f"median {times[len(times) // 2]:.2f}, longest {times[-1]:.2f}, sum {sum(times):.1f}.",
        "",
        *_marks_table(measured),
        "| Question | Expected | Outcome | Cites the right passage | Seconds | |",
        "|---|---|---|---|---|---|",
    ]
    for r in rows:
        expected = "an answer" if r["expected_phrase"] else "`not_found`"
        cited = {None: "-", True: "yes", False: "no"}[r["right_passage"]]
        out.append(
            f"| `{r['id']}` {r['query']} | {expected} | {r['outcome']} | {cited} | {r['seconds']:.2f} | {_yes(r['ok'])} |"
        )
    return [*out, "", *_full_answers(rows)]


def _classification_part(part: Stored) -> list[str]:
    head, rows = part
    return [
        "### Classification before and after",
        "",
        f"{len(rows)} different requests of the evaluation suites, each once with the old and once with the new intent list, "
        f"commit `{head['commit'][:7]}`, {head['seconds']} s.",
        "",
        *_marks_table([_classification_mark(rows)]),
        "| Case that changed or is wrong | Expected | Before | After |",
        "|---|---|---|---|",
        *(
            f"| `{r['id']}` | {r['expected']} | {r['before']} | {r['after']} |"
            for r in rows
            if not r["before"] == r["after"] == r["expected"]
        ),
        "",
    ]


def report() -> str:
    """The report as Markdown, from the stored runs only. Every run is listed, also a part that was not run."""
    results: dict[int, list[bool | None]] = {}
    overview = ["| Run | Part | Measure | Pass mark | Measured | |", "|---|---|---|---|---|---|"]  # fmt: skip
    details: list[str] = []
    for run in range(1, RUN + 1):
        details += [f"## Run {run}", ""]
        parts = [(f"30 questions, `{EMBEDDERS[e]}`", e, marks) for e in EMBEDDERS]
        parts.append(("Classification", "classification", lambda rows: [_classification_mark(rows)]))  # fmt: skip
        if run > 1:
            parts += [
                (f"Confirmation, `{EMBEDDERS[e]}`", f"confirm_{e}", confirmation_marks)
                for e in EMBEDDERS
            ]
        for title, name, measure in parts:
            part = _read(name, run)
            if part is None:
                results.setdefault(run, []).append(None)
                overview.append(f"| {run} | {title} | - | - | not run | |")
                details += [f"{title}: not run.", ""]
                continue
            measured = measure(part[1])
            results.setdefault(run, []).extend(m["ok"] for m in measured)
            overview += [
                f"| {run} | {title} | {m['measure']} | {m['mark']} | {m['measured']} | {_yes(m['ok'])} |"
                for m in measured
            ]
            if name == "classification":
                details += _classification_part(part)
            else:
                details += _question_part(title.split(",")[0], part, measured)
    return "\n".join(
        [
            "# F35: answers from project documents, acceptance runs",
            "",
            "Written by `scripts/f35_answers.py` from `F35_runs/`. Questions and pass marks: `features/F35_knowledge-workspace.md`, "
            "section 6, frozen on 2026-12-27 before run 1. Each part of a run is made once, each has to meet its marks by "
            "itself, and results are never combined across runs.",
            "",
            "- `q01`-`q10` and `n01`-`n03` were also asked in the trial on 2026-12-27, before run 1. `u01`-`u17` were new in run 1. "
            "**From run 2 on, all 30 have been seen, and the repairs of D-085 were chosen knowing the results.**",
            "- `c01`-`c10` (D-085) are a set of their own with a mark of their own. **They were written knowing the misses of "
            "run 1:** new to the model, not blind.",
            "- `c11`-`c20` (D-086) are the set of run 3, with the same mark. **They were written knowing the misses of runs 1 "
            "and 2 and the number rule of D-086;** two of them (`c14`, `c17`) are of the kind that this rule catches.",
            "- **Run 3 is the last tuning round (D-086).** If it misses any mark, F35 closes as built, with the acceptance "
            "mark not met. No mark is lowered.",
            "- The marks do not see whether a cited sentence answers the question. Read the full texts of the answered questions.",
            "",
            "## Every run",
            "",
            *overview,
            "",
            *(f"- {_verdict(run, results[run])}" for run in results),
            "",
            *details,
        ]
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "what", choices=("smoke", "answers", "confirm", "classify", "report")
    )
    parser.add_argument("embedder", nargs="?", choices=tuple(EMBEDDERS))
    args = parser.parse_args()
    if args.what in ("answers", "confirm"):
        if args.embedder is None:
            parser.error(f"{args.what} needs hashing or nomic")
        run_answers(args.embedder, confirm=args.what == "confirm")
    elif args.what == "classify":
        run_classify()
    elif args.what == "smoke":
        smoke()
    else:
        REPORT.write_text(report(), encoding="utf-8")
        print(REPORT)


if __name__ == "__main__":
    main()
