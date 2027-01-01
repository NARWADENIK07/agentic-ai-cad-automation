"""Command line of the cloud measurement of whole parts (F39, D-103). Each run needs its own yes of the owner.

    python -m agent_core.eval.part_cloud freeze
    python -m agent_core.eval.part_cloud run --set practice --model claude-haiku-5-5 --allow-external
    python -m agent_core.eval.part_cloud run --set held_out --model claude-haiku-5-5 --allow-external
    python -m agent_core.eval.part_cloud resume FOLDER --allow-external
    python -m agent_core.eval.part_cloud report FOLDER

Sent: our prompt, our answer format and the text of one request. There is no second try and no retry. The key is read
by the provider adapter only, from the terminal of the person who starts the run. Results and the spending record go to
``~/cadstudio_evals/F39-cloud``. The 40 held-out requests have been seen, so a run on them is a second look.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

from agent_core.drafting import PartDraft
from agent_core.drafting.ask_model import ask_for_draft
from agent_core.eval.__main__ import _commit
from agent_core.eval.metrics import Call
from agent_core.eval.part_cases import PartCase, load_parts
from agent_core.eval.part_freeze import (
    HELD_OUT,
    HELD_OUT_ITEM,
    PRACTICE,
    Freeze,
    check_freeze,
    committed_blob,
    current_items,
    held_out_gate,
    sha256,
    write_freeze,
)
from agent_core.eval.part_main import render
from agent_core.eval.part_runner import (
    GONE,
    LATE,
    LINES,
    RECORD,
    Ask,
    Interrupted,
    Line,
    Refused,
    Settings,
    TwoCalls,
    begin,
    read_lines,
    run_set,
    write_whole,
)
from agent_core.eval.part_scores import Score, State, not_answered, score, summarize
from agent_core.eval.part_spending import (
    LIMIT_MICROUSD,
    LimitReached,
    Metered,
    Spending,
    alone,
)
from agent_core.eval.runner import RecordingProvider
from common.config import PROJECT_ROOT
from common.errors import CADError, ErrorCode
from llm_gateway import (
    ChatResult,
    LLMGateway,
    LLMProvider,
    Message,
    PrivacyPolicy,
    RetryPolicy,
)
from llm_gateway.config import ProviderEntry, build_provider, load_providers_config
from llm_gateway.schema import strict_schema

ROOT = Path.home() / "cadstudio_evals" / "F39-cloud"
PROMPT_VERSION = 6
# model: its name in configs/model_providers.yaml. The order is the order of the owner (D-103).
MODELS = {"claude-haiku-5-5": "anthropic_haiku", "claude-sonnet-5-6": "anthropic"}
RUNS = {"practice": 1, "held_out": 3}
SECOND_LOOK = "Second look at seen requests"
# What the measurement depends on besides the files of ``frozen_files``.
FILES = (
    "agent_core/eval/part_cloud.py", "agent_core/eval/part_spending.py", "agent_core/eval/part_main.py",
    "agent_core/eval/runner.py", "agent_core/prompts/__init__.py", "llm_gateway/models.py", "llm_gateway/schema.py",
    "llm_gateway/service.py", "llm_gateway/config.py", "llm_gateway/providers/_http.py", "llm_gateway/providers/anthropic.py",
)  # fmt: skip


# ---- the model and its settings ----------------------------------------------------------------------------
def entry_of(model: str) -> ProviderEntry:
    return load_providers_config().providers[MODELS[model]]


def provider_for(model: str, *, environ: Mapping[str, str] | None = None, transport: httpx.BaseTransport | None = None) -> LLMProvider:  # fmt: skip
    return build_provider(MODELS[model], load_providers_config(), environ=environ, transport=transport)  # fmt: skip


def settings_of(model: str, set_: str) -> Settings:
    """The same for both sets. No temperature and no seed is sent: the interface of the provider has none."""
    entry = entry_of(model)
    if entry.model != model or entry.price is None or entry.max_output_tokens is None:
        raise Refused(f"The configuration of {model} has no price or no output limit, or names another model.")  # fmt: skip
    return Settings(context_tokens=100_000, output_tokens=entry.max_output_tokens, run_minutes=120.0, prompt_version=PROMPT_VERSION)  # fmt: skip


def frozen_items(models: list[str]) -> dict[str, str]:
    """Everything a run depends on, without the held-out requests."""
    told = {m: (f"{m} (a pinned name; the provider gives no checksum)", settings_of(m, "held_out")) for m in models}  # fmt: skip
    out = current_items(PROMPT_VERSION, told)
    for m in models:
        out |= {f"{key} of {m}": "not sent" for key in ("temperature", "seed", "think")}
        out[f"provider entry of {m}"] = json.dumps(entry_of(m).model_dump(mode="json"), sort_keys=True)  # fmt: skip
    out |= {name: sha256((PROJECT_ROOT / name).read_bytes()) for name in FILES}
    schema = json.dumps(strict_schema(PartDraft.model_json_schema()), sort_keys=True)
    out["answer format"] = sha256(schema.encode())
    out["limit of all cloud runs, millionths of a dollar"] = str(LIMIT_MICROUSD)
    return out


# ---- one try ---------------------------------------------------------------------------------------------------
class OneCall(TwoCalls):
    """A second call would also send the first answer of the model. It is never made."""

    def chat(self, messages: list[Message], **options: Any) -> ChatResult:
        if self._calls:
            raise CADError(ErrorCode.LLM_OUTPUT_INVALID, "There is no second try.", details={"reason": "one_call"})  # fmt: skip
        return super().chat(messages, **options)


_ANSWERED = {"output_truncated": "cut", "schema_not_met": "broken", "model_refused": "error", "unreadable_answer": "error"}  # fmt: skip


def _state(call: Call) -> State:
    """Raises when the provider did not serve: that is no result of the model, and nothing is sent again."""
    if call.error is None:
        return "ok" if call.answer is not None else "broken"
    if call.error in LATE:
        return "timeout"
    if call.error in _ANSWERED:
        return _ANSWERED[call.error]  # type: ignore[return-value]
    if call.error in GONE or call.error == "temporarily_unavailable":
        raise Interrupted
    raise Refused(f"The provider did not accept the call ({call.error}).")


def first_try(allow_external: bool) -> Ask:
    """Asks once. Without the permission of this one command the gateway refuses before anything is sent."""

    def ask(case: PartCase, recorder: RecordingProvider, settings: Settings) -> tuple[Score, str | None, Score | None, list[Call]]:  # fmt: skip
        gateway = LLMGateway(
            OneCall(recorder, settings),
            policy=PrivacyPolicy(allow_external_data_transfer=allow_external),
            retry=RetryPolicy(max_attempts=1),
            timeout_seconds=settings.request_seconds,
        )
        ask_for_draft(gateway, case.request, version=settings.prompt_version)
        if not recorder.calls:
            raise Refused("The model was not called.")
        call = recorder.calls[0]
        state = _state(call)
        found = score(case, PartDraft.model_validate(call.answer)) if state == "ok" else not_answered(case, state)  # fmt: skip
        return found, None, None, recorder.calls

    return ask


# ---- the report ----------------------------------------------------------------------------------------------------
_LEFT_OUT = ("| After one correction", "| Corrections made")


def _dollars(microusd: int) -> str:
    return f"{microusd / 1_000_000:.4f}"


def report(root: Path, folder: Path) -> str:
    """Counts and costs only. An unfinished measurement says so first."""
    record = json.loads((folder / RECORD).read_text(encoding="utf-8"))
    lines, total, runs = read_lines(folder), record["requests"], record["runs"]
    held, spending = record["set"] == "held_out", Spending(root, LIMIT_MICROUSD)
    mine = [e for e in spending.entries() if e.folder == folder.name]
    by_run = {r: [x for x in lines if x.run == r] for r in range(1, runs + 1)}
    whole = sum(len(x) == total for x in by_run.values())
    out = [f"# {SECOND_LOOK if held else 'Connection check on the practice set'}", ""]
    if whole < runs:
        out += [f"**INCOMPLETE: {whole} of {runs} runs are whole.** It does not count as reaching the target.", ""]  # fmt: skip
    if lines:
        table = [x for x in render(record, lines, total).splitlines() if not x.startswith(_LEFT_OUT)]  # fmt: skip
        out += [x.replace("First try only, unless a row says otherwise.", "First try only; no second try is sent.").replace(", corrections included", "") for x in table]  # fmt: skip
        shown = [[e for e in mine if e.run == r] for r in sorted({x.run for x in lines})]  # fmt: skip
        out.append(f"| Real cost, in US dollars | {' | '.join(_dollars(sum(e.microusd for e in es)) for es in shown)} |")  # fmt: skip
        out.append(f"| Calls without an answer, counted in full | {' | '.join(str(sum(not e.settled for e in es)) for es in shown)} |")  # fmt: skip
    else:
        out.append("No request was answered.")
    served = sorted({e.served for e in mine if e.served})
    out += [
        "",
        f"- Cost of this measurement: ${_dollars(sum(e.microusd for e in mine))}. All cloud runs of F39 together: ${_dollars(spending.total())} of ${spending.limit / 1_000_000:.2f}.",  # fmt: skip
        f"- Answered by: {', '.join(served) or 'nobody'}. No temperature and no seed is sent, so runs can differ.",
    ]  # fmt: skip
    if held:
        out += _verdict(by_run) if whole == runs else []
        out.append("- These requests have been seen before. It releases nothing: unseen requests have to confirm it.")  # fmt: skip
        out.append("- Not to be compared directly with `qwen3:14b`: the checks, the output limit and the thinking differ.")  # fmt: skip
    else:
        out.append("- The prompt was tuned on these requests. This run shows the connection, the format and the cost.")  # fmt: skip
    return "\n".join(out)


def _verdict(by_run: dict[int, list[Line]]) -> list[str]:
    found = [summarize([x.first for x in lines]) for lines in by_run.values()]
    weakest, of = min(f["valid"] for f in found)
    invented = max(f["invented"][0] for f in found)
    needed = math.ceil(0.8 * of)
    reached = "reached" if weakest >= needed and not invented else "missed"
    return [f"- Weakest run: {weakest} of {of} valid plans ({needed} needed), at most {invented} requests with an invented value (0 needed). Numbers of the target: {reached}."]  # fmt: skip


# ---- running ---------------------------------------------------------------------------------------------------------
def _runs_of(root: Path, model: str, set_: str) -> list[tuple[Path, bool]]:
    """(folder, whether it is whole) of the measurements of ``model``."""
    found = []
    for path in sorted(root.glob(f"*/{RECORD}")):
        record = json.loads(path.read_text(encoding="utf-8"))
        if (record["model"], record["set"]) == (model, set_):
            found.append((path.parent, len(read_lines(path.parent)) == record["requests"] * record["runs"]))  # fmt: skip
    return found


def _check_order(root: Path, model: str, set_: str) -> None:
    """Haiku first; the connection check before the held-out requests; each of them once."""
    first = next(iter(MODELS))
    if model != first and not any(w for _, w in _runs_of(root, first, "held_out")):
        raise Refused(f"{model} waits until the sitting of {first} is whole.")
    if _runs_of(root, model, set_):
        raise Refused(f"{model} has had its run on this set. An unfinished one goes on with: resume FOLDER.")  # fmt: skip
    if set_ == "held_out" and not any(w for _, w in _runs_of(root, model, "practice")):
        raise Refused("The run on the practice set comes first.")


def _run(root: Path, folder: Path, record: dict[str, Any], provider: LLMProvider) -> int:  # fmt: skip
    model, set_, entry = record["model"], record["set"], entry_of(record["model"])
    settings = settings_of(model, set_)
    assert entry.price is not None and entry.max_output_tokens is not None

    def now() -> dict[str, str]:
        return frozen_items([model])

    if set_ == "held_out":
        gate = held_out_gate(root, model, folder, now, HELD_OUT)
        gate(0)
        cases, more = load_parts(HELD_OUT), {"sha256 of the held-out requests": sha256(HELD_OUT.read_bytes())}  # fmt: skip
    else:

        def gate(run: int) -> None:
            check_freeze(root, {**now(), HELD_OUT_ITEM: committed_blob(HELD_OUT)}, model)  # fmt: skip

        gate(0)
        cases, more = load_parts(PRACTICE), {}
    spending = Spending(root, LIMIT_MICROUSD)
    metered = Metered(provider, entry.price, entry.max_output_tokens, spending, folder.name)  # fmt: skip

    def before(run: int) -> None:
        gate(run)
        metered.run = run

    begin(folder, {**record, "requests": len(cases), "checksums": {**now(), **more}})
    print(f"folder {folder}")
    end, message = 0, ""
    try:
        run_set(
            cases, metered, settings, folder, runs=record["runs"], before_run=before, ask=first_try(True), external=True,
            secrecy="open" if set_ == "practice" else "counts", show=lambda text: print(text, flush=True),
        )  # fmt: skip
    except LimitReached:
        end, message = 4, "Stopped: the next call could pass the limit of all cloud runs. It was not sent."  # fmt: skip
    except Interrupted:
        end, message = 3, f"Interrupted: the provider does not answer. Nothing is sent again by itself. Go on with: resume {folder}"  # fmt: skip
    except Refused as exc:
        end, message = 2, f"Refused: {exc}"
    finally:
        if (folder / LINES).exists():
            write_whole(folder / "report.md", report(root, folder) + "\n")
    print(report(root, folder))
    if message:
        print(message)
    return end


def _freeze(root: Path, started: datetime) -> int:
    items = {**frozen_items(list(MODELS)), HELD_OUT_ITEM: committed_blob(HELD_OUT)}
    freeze = Freeze(created=started.isoformat(timespec="seconds"), commit=_commit(), server_version="none: cloud models", items=items)  # fmt: skip
    root.mkdir(parents=True, exist_ok=True)
    print(write_freeze(root, freeze))
    print("\n".join(f"{v}  {k}" for k, v in items.items()))
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m agent_core.eval.part_cloud")
    todo = parser.add_subparsers(dest="todo", required=True)
    run = todo.add_parser("run")
    run.add_argument("--set", choices=list(RUNS), required=True)
    run.add_argument("--model", choices=list(MODELS), required=True)
    resume = todo.add_parser("resume")
    resume.add_argument("folder", type=Path)
    for each in (run, resume):
        each.add_argument("--allow-external", action="store_true", help="send the texts of the requests to the provider, for this command only")  # fmt: skip
    todo.add_parser("freeze")
    todo.add_parser("report").add_argument("folder", type=Path)
    return parser


def main(
    argv: list[str] | None = None, *, root: Path = ROOT, environ: Mapping[str, str] | None = None,
    transport: httpx.BaseTransport | None = None,
) -> int:  # fmt: skip
    """0: done. 2: refused. 3: interrupted. 4: the spending limit. ``environ`` and ``transport`` are for tests."""
    args = _parser().parse_args(argv)
    started = datetime.now().astimezone()
    try:
        if args.todo == "freeze":
            return _freeze(root, started)
        if args.todo == "report":
            print(report(root, args.folder))
            return 0
        if not args.allow_external:
            raise Refused("The texts of the requests would leave this machine. Add --allow-external to allow it for this command.")  # fmt: skip
        with alone(root):
            if args.todo == "resume":
                folder = args.folder
                if folder.resolve().parent != root.resolve() or not (folder / RECORD).exists():  # fmt: skip
                    raise Refused("This is not a folder of a cloud run.")
                record = json.loads((folder / RECORD).read_text(encoding="utf-8"))
                record = {k: v for k, v in record.items() if k not in ("requests", "checksums")}  # fmt: skip
            else:
                _check_order(root, args.model, args.set)
                folder = root / f"{started:%Y%m%d-%H%M%S}-{args.model}-{args.set}"
                record = {
                    "model": args.model, "set": args.set, "runs": RUNS[args.set], "commit": _commit(),
                    "settings": settings_of(args.model, args.set).model_dump(), "started": started.isoformat(timespec="seconds"),
                }  # fmt: skip
            provider = provider_for(record["model"], environ=environ, transport=transport)  # fmt: skip
            if not getattr(provider, "configured", False):
                raise Refused("The key of the provider is not set in this terminal.")
            return _run(root, folder, record, provider)
    except Refused as exc:
        print(f"Refused: {exc}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
