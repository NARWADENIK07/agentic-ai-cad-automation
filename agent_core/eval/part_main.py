"""Command line of the measurement of whole parts (F39 step 2).

    python -m agent_core.eval.part_main run --set practice --model llama3.1:8b --prompt 1
    python -m agent_core.eval.part_main run --set practice --model qwen3:14b --prompt 1 --think off --runs 3
    python -m agent_core.eval.part_main resume FOLDER
    python -m agent_core.eval.part_main freeze --prompt 1 --think off
    python -m agent_core.eval.part_main run --set held_out --model qwen3:14b --prompt 1 --think off --runs 3
    python -m agent_core.eval.part_main report FOLDER [--score-again]

Only the two local models that D-103 names. Results go to ``~/cadstudio_evals/F39-step2``, never into the project. Of
the held-out requests only counts are shown.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

from agent_core.eval.__main__ import _commit
from agent_core.eval.part_cases import PartCase, load_parts
from agent_core.eval.part_freeze import (
    HELD_OUT,
    HELD_OUT_ITEM,
    PRACTICE,
    Freeze,
    committed_blob,
    current_items,
    held_out_gate,
    sha256,
    write_freeze,
)
from agent_core.eval.part_runner import (
    LINES,
    RECORD,
    Interrupted,
    Line,
    Refused,
    Settings,
    begin,
    over_time,
    read_lines,
    run_set,
    score_again,
    write_whole,
)
from agent_core.eval.part_scores import MEASURES, Score, summarize, wilson
from llm_gateway.providers.ollama import OllamaProvider, is_loopback_url

ROOT = Path.home() / "cadstudio_evals" / "F39-step2"
SERVER = "http://localhost:11434"
# model: (the digest that D-103 was decided with, whether it can think)
MODELS = {"llama3.1:8b": ("46e0c10c039e", False), "qwen3:14b": ("bdbd181c33f2", True)}
MINUTES = {"practice": 90.0, "held_out": 120.0}


class Server:
    """What the local model server says about itself."""

    def __init__(self, base_url: str = SERVER, transport: httpx.BaseTransport | None = None) -> None:  # fmt: skip
        if not is_loopback_url(base_url):
            raise Refused("Only a model server on this machine is used.")
        self.base_url, self._transport = base_url, transport

    def _ask(self, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            with httpx.Client(transport=self._transport, timeout=300) as client:
                url = f"{self.base_url}{path}"
                answer = client.get(url) if body is None else client.post(url, json=body)  # fmt: skip
        except httpx.HTTPError as exc:
            raise Interrupted from exc
        if answer.status_code != 200:
            raise Refused(f"The model server answered {answer.status_code} to {path}.")
        return answer.json()

    def version(self) -> str:
        return str(self._ask("/api/version")["version"])

    def digest(self, model: str) -> str:
        """Refused when the model is not installed, runs elsewhere, or is not the one that was decided."""
        entry = next((m for m in self._ask("/api/tags")["models"] if m["name"] == model), None)  # fmt: skip
        if entry is None or entry.get("remote_host") or entry.get("remote_model"):
            raise Refused(f"{model} is not installed on this machine.")
        if not entry["digest"].startswith(MODELS[model][0]):
            raise Refused(f"The digest of {model} has changed.")
        return str(entry["digest"])

    def load(self, model: str, context: int) -> None:
        """Load the model without a question, and make sure that all of it is on the graphics card."""
        other = [m["name"] for m in self._ask("/api/ps")["models"] if m["name"] not in MODELS]  # fmt: skip
        if other:
            raise Refused(f"The server is busy with another model: {', '.join(other)}.")
        self._ask("/api/generate", {"model": model, "options": {"num_ctx": context}, "keep_alive": "10m"})  # fmt: skip
        entry = next((m for m in self._ask("/api/ps")["models"] if m["name"] == model), None)  # fmt: skip
        if entry is None or entry["size_vram"] < entry["size"]:
            raise Refused(f"{model} does not fit into the graphics memory.")


def settings_of(model: str, set_: str, prompt: int, think: str | None) -> Settings:
    can_think = MODELS[model][1]
    if can_think != (think is not None):
        raise Refused(f"{model} {'needs' if can_think else 'has no'} --think.")
    return Settings(run_minutes=MINUTES[set_], prompt_version=prompt, think=None if think is None else think == "on")  # fmt: skip


# ---- the report --------------------------------------------------------------------------------------------
def rate(pair: tuple[int, int]) -> str:
    good, of = pair
    found = wilson(good, of)
    if found is None:
        return "none"
    return f"{good} of {of} ({100 * found[0]:.0f} to {100 * found[1]:.0f}%)"


def _after(line: Line) -> Score:
    return line.corrected or line.first


def render(record: dict[str, Any], lines: list[Line], total: int) -> str:
    """Counts only, for every set. Each run apart; the runs are never added together."""
    settings = Settings.model_validate(record["settings"])
    runs = sorted({x.run for x in lines})
    by_run = [[x for x in lines if x.run == r] for r in runs]
    think = {None: "", True: ", thinking on", False: ", thinking off"}[settings.think]
    out = [
        f"## {record['model']}{think}, prompt v{settings.prompt_version}, set {record['set']}",
        "",
        "First try only, unless a row says otherwise. In brackets the 95 percent Wilson interval.",
        "",
        f"| Measure | {' | '.join(f'Run {r}' for r in runs)} |",
        "|---|" + "---|" * len(runs),
    ]

    def row(name: str, cells: list[str]) -> None:
        out.append(f"| {name} | {' | '.join(cells)} |")

    incomplete = {r for r, done in zip(runs, by_run, strict=True) if len(done) < total}
    row("Requests", [f"{len(d)} of {total}{', INCOMPLETE' if r in incomplete else ''}" for r, d in zip(runs, by_run, strict=True)])  # fmt: skip
    first = [summarize([x.first for x in d]) for d in by_run]
    after = [summarize([_after(x) for x in d]) for d in by_run]
    for key, (name, _) in MEASURES.items():
        row(name, [rate(s[key]) for s in first])
    for key in ("valid", "right_part", "right_questions", "refused", "invented"):
        row(f"After one correction: {MEASURES[key][0][0].lower()}{MEASURES[key][0][1:]}", [f"{s[key][0]} of {s[key][1]}" for s in after])  # fmt: skip
    row("Corrections made (broken answer, fault in the draft)", [f"{sum(x.correction == 'format' for x in d)}, {sum(x.correction == 'checks' for x in d)}" for d in by_run])  # fmt: skip
    row("Needless questions, missed questions", [f"{sum(len(x.first.needless) for x in d)}, {sum(len(x.first.missed) for x in d)}" for d in by_run])  # fmt: skip
    row("Questions per request", [f"{statistics.fmean(x.first.asked for x in d):.2f}" for d in by_run])  # fmt: skip
    row("Refused shapes drafted as something else", [str(sum(x.first.drafted_instead for x in d)) for d in by_run])  # fmt: skip
    row("No usable answer", [", ".join(f"{k} {n}" for k, n in sorted(Counter(x.first.state for x in d if not x.first.answered).items())) or "0" for d in by_run])  # fmt: skip
    row("Time of the run, corrections included", [f"{sum(x.all_seconds for x in d) / 60:.1f} min{' (over the limit)' if over_time(d, settings) else ''}" for d in by_run])  # fmt: skip
    row("Seconds per first answer: median, longest", [f"{statistics.median(x.seconds for x in d):.1f}, {max(x.seconds for x in d):.1f}" for d in by_run])  # fmt: skip
    row("Tokens in, out (first answers)", [f"{sum(x.prompt_tokens for x in d)}, {sum(x.completion_tokens for x in d)}" for d in by_run])  # fmt: skip
    return "\n".join(out)


def _report(folder: Path, again: bool = False) -> str:
    record = json.loads((folder / RECORD).read_text(encoding="utf-8"))
    lines = read_lines(folder)
    if again:
        if record["set"] != "practice":
            raise Refused("Only the practice set is scored again.")
        lines = score_again(lines, load_parts(PRACTICE))
    return render(record, lines, record["requests"])


# ---- running -----------------------------------------------------------------------------------------------------
def _run(root: Path, folder: Path, record: dict[str, Any], server: Server) -> int:
    model, set_ = record["model"], record["set"]
    settings = Settings.model_validate(record["settings"])

    def now() -> dict[str, str]:
        return current_items(settings.prompt_version, {model: (server.digest(model), settings)})  # fmt: skip

    def load(run: int) -> None:
        server.load(model, settings.context_tokens)

    if set_ == "held_out":
        gate = held_out_gate(root, model, folder, now)
        gate(0)

        def before(run: int) -> None:
            load(run)
            gate(run)

        cases: list[PartCase] = load_parts(HELD_OUT)
        fixed = {**now(), "sha256 of the held-out requests": sha256(HELD_OUT.read_bytes())}  # fmt: skip
    else:
        before, cases, fixed = load, load_parts(PRACTICE), now()
    record = {**record, "requests": len(cases), "checksums": fixed, "server_version": server.version()}  # fmt: skip
    begin(folder, record)
    provider = OllamaProvider(
        base_url=server.base_url, model=model, context_size=settings.context_tokens, seed=settings.seed,
        max_output_tokens=settings.output_tokens, think=settings.think,
    )  # fmt: skip
    print(f"folder {folder}")
    try:
        run_set(
            cases, provider, settings, folder, runs=record["runs"], before_run=before,
            secrecy="open" if set_ == "practice" else "counts", show=lambda text: print(text, flush=True),
        )  # fmt: skip
    except Interrupted:
        print(f"Interrupted: the model server does not answer. Go on with: resume {folder}")  # fmt: skip
        return 3
    finally:
        if (folder / LINES).exists():
            write_whole(folder / "report.md", _report(folder) + "\n")
    print(_report(folder))
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m agent_core.eval.part_main")
    todo = parser.add_subparsers(dest="todo", required=True)
    run = todo.add_parser("run")
    run.add_argument("--set", choices=list(MINUTES), required=True)
    run.add_argument("--model", choices=list(MODELS), required=True)
    run.add_argument("--runs", type=int, choices=(1, 2, 3), default=1)
    freeze = todo.add_parser("freeze")
    for each in (run, freeze):
        each.add_argument("--prompt", type=int, required=True)
        each.add_argument("--think", choices=("on", "off"), help="for qwen3:14b")
    todo.add_parser("resume").add_argument("folder", type=Path)
    report = todo.add_parser("report")
    report.add_argument("folder", type=Path)
    report.add_argument("--score-again", action="store_true")
    return parser


def main(argv: list[str] | None = None, *, root: Path = ROOT, server: Server | None = None) -> int:  # fmt: skip
    """0: done. 2: refused. 3: interrupted, the run can go on."""
    args = _parser().parse_args(argv)
    started = datetime.now().astimezone()
    try:
        if args.todo == "report":
            print(_report(args.folder, args.score_again))
            return 0
        server = server or Server()
        if args.todo == "resume":
            record = json.loads((args.folder / RECORD).read_text(encoding="utf-8"))
            return _run(root, args.folder, record, server)
        if args.todo == "freeze":
            models = {
                m: (server.digest(m), settings_of(m, "held_out", args.prompt, args.think if can else None))
                for m, (_, can) in MODELS.items()
            }  # fmt: skip
            items = {**current_items(args.prompt, models), HELD_OUT_ITEM: committed_blob(HELD_OUT)}  # fmt: skip
            freeze = Freeze(created=started.isoformat(timespec="seconds"), commit=_commit(), server_version=server.version(), items=items)  # fmt: skip
            root.mkdir(parents=True, exist_ok=True)
            print(write_freeze(root, freeze))
            print("\n".join(f"{v}  {k}" for k, v in items.items()))
            return 0
        settings = settings_of(args.model, args.set, args.prompt, args.think)
        if args.set == "held_out" and args.runs != 3:
            raise Refused("The held-out requests are one sitting of three runs.")
        record = {
            "model": args.model, "set": args.set, "runs": args.runs, "settings": settings.model_dump(), "commit": _commit(),
            "started": started.isoformat(timespec="seconds"),
        }  # fmt: skip
        name = f"{started:%Y%m%d-%H%M%S}-{args.model.replace(':', '-')}-{args.set}"
        return _run(root, root / name, record, server)
    except Refused as exc:
        print(f"Refused: {exc}")
        return 2
    except Interrupted:
        print("Interrupted: the model server does not answer.")
        return 3


if __name__ == "__main__":
    sys.exit(main())
