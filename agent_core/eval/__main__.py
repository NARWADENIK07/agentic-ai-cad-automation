"""Command line of the evaluation (F36).

    python -m agent_core.eval --suite golden --provider ollama --runs 3
    python -m agent_core.eval --suite golden --provider anthropic --allow-external --max-cost-usd 1.00
    python -m agent_core.eval --render output/evals/F36/a.json output/evals/F36/b.json --out report.md

A cloud provider gets the texts of the test cases, nothing else, and only with ``--allow-external``. The setting
``allow_external_data_transfer`` of the server is not changed by that.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import httpx

from agent_core.eval.metrics import Outcome, score
from agent_core.eval.report import Measurement, render
from agent_core.eval.runner import RecordingProvider, run_cases
from agent_core.eval.suites import SUITES, load_suite
from common.config import PROJECT_ROOT
from common.errors import CADError
from llm_gateway import LLMProvider, build_provider, load_providers_config

DEFAULT_FOLDER = PROJECT_ROOT / "output" / "evals" / "F36"


def _commit() -> str:
    """The commit of the code, with ``+changes`` when files under version control differ from it."""
    try:
        run = lambda *a: subprocess.run(  # noqa: E731
            ["git", *a], cwd=PROJECT_ROOT, capture_output=True, text=True, check=True
        ).stdout.strip()
        dirty = run("status", "--porcelain", "--untracked-files=no")
        return run("rev-parse", "--short", "HEAD") + ("+changes" if dirty else "")
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def _ollama_digest(base_url: str, model: str) -> str | None:
    try:
        models = httpx.get(f"{base_url}/api/tags", timeout=5).json()["models"]
        return next(m["digest"] for m in models if m["name"] == model)
    except (httpx.HTTPError, ValueError, KeyError, StopIteration):
        return None


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m agent_core.eval")
    parser.add_argument("--suite", choices=[*SUITES, "all"], default="golden")
    parser.add_argument("--provider", help="an entry of configs/model_providers.yaml")
    parser.add_argument("--model", help="another model of a local provider")
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--allow-external", action="store_true")
    parser.add_argument("--max-cost-usd", type=float, default=1.0)
    parser.add_argument("--providers-config", type=Path)
    parser.add_argument("--out", type=Path, help="the Markdown report")
    parser.add_argument("--render", type=Path, nargs="+", metavar="JSON")
    return parser


def main(
    argv: list[str] | None = None,
    *,
    print_fn: Callable[[str], None] = print,
    provider_factory: Callable[..., LLMProvider] = build_provider,
) -> int:
    """0: done. 1: stopped at the cost limit. 2: refused, nothing was sent."""
    parser = _parser()
    args = parser.parse_args(argv)
    if args.render:
        files = [f.read_text(encoding="utf-8") for f in args.render]
        text = render([Measurement.model_validate_json(f) for f in files])
        if args.out:
            args.out.write_text(text + "\n", encoding="utf-8")
        else:
            print_fn(text)
        return 0
    if args.runs < 1 or args.max_cost_usd <= 0:
        parser.error("--runs and --max-cost-usd must be positive")

    try:
        config = load_providers_config(args.providers_config)
        name = args.provider or config.default_provider
        if args.model and name in config.providers:
            entry = config.providers[name].model_copy(update={"model": args.model})
            config = config.model_copy(
                update={"providers": {**config.providers, name: entry}}
            )
        inner = provider_factory(name, config)
        entry = config.providers[name]
    except CADError as exc:
        print_fn(exc.message)
        return 2
    info = inner.info
    if not info.is_local:
        problem = None
        if not args.allow_external:
            problem = f"{name} is an external provider. Add --allow-external to send it the texts of the test cases."
        elif args.model:
            problem = "An external model needs its own entry with a price in configs/model_providers.yaml."
        elif entry.price is None or entry.max_output_tokens is None:
            problem = f"{name} has no price or no max_output_tokens, so the cost cannot be limited."
        elif not getattr(inner, "configured", True):
            problem = f"Set the {entry.api_key_env} environment variable first."
        if problem:
            print_fn(problem)
            return 2

    cases = load_suite(args.suite)
    by_id = {c.id: c for c in cases}
    provider = RecordingProvider(
        inner,
        price=entry.price,
        max_cost_microusd=int(args.max_cost_usd * 1_000_000),
        max_output_tokens=entry.max_output_tokens or 0,
    )
    started, commit = datetime.now().astimezone(), _commit()

    def show(outcome: Outcome) -> None:
        found = score(by_id[outcome.case_id], outcome)
        mark = "PASS" if found.passed else "FAIL"
        print_fn(
            f"{mark} run {outcome.run} {outcome.case_id}  {'; '.join(found.problems)}"
        )

    outcomes, complete = run_cases(
        cases,
        provider,
        runs=args.runs,
        allow_external=args.allow_external,
        retry=config.retry,
        timeout_seconds=max(config.timeout_seconds, 180.0)
        if info.is_local
        else config.timeout_seconds,
        on_case=show,
    )
    settings = {
        k: str(v)
        for k in ("effort", "max_output_tokens")
        if (v := getattr(entry, k)) is not None
    }
    measurement = Measurement(
        provider=name,
        model=info.model_id,
        served_models=sorted(provider.served_models),
        digest=_ollama_digest(entry.base_url or "http://localhost:11434", info.model_id)
        if entry.kind == "ollama"
        else None,
        is_local=info.is_local,
        settings=settings,
        started_at=started.isoformat(timespec="seconds"),
        commit=commit,
        suite=args.suite,
        runs=args.runs,
        complete=complete,
        outcomes=outcomes,
    )
    stem = f"{started:%Y%m%d-%H%M%S}-{name}-{args.suite}"
    out = args.out or DEFAULT_FOLDER / f"{stem}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    raw = out.with_suffix(".json")
    raw.write_text(measurement.model_dump_json(indent=1), encoding="utf-8")
    out.write_text(render([measurement]) + "\n", encoding="utf-8")
    passed = sum(score(by_id[o.case_id], o).passed for o in outcomes)
    print_fn(
        f"{passed} of {len(outcomes)} passed; cost {provider.spent_microusd / 1_000_000:.4f} USD; report {out}, answers {raw}"
    )
    if not complete:
        print_fn("Stopped: the next call could exceed --max-cost-usd.")
    return 0 if complete else 1


if __name__ == "__main__":
    sys.exit(main())
