"""The recorded measurement (JSON) and its Markdown report (F36)."""

from __future__ import annotations

from collections import Counter

from pydantic import BaseModel, ConfigDict, Field

from agent_core.eval.metrics import Outcome, Summary, score, summarize
from agent_core.eval.suites import SUITES, Case, load_suite


class Measurement(BaseModel):
    """One model on one or both suites, with everything needed to score it again."""

    model_config = ConfigDict(extra="forbid")

    provider: str
    model: str
    served_models: list[str] = Field(default_factory=list)
    digest: str | None = None
    is_local: bool
    settings: dict[str, str] = Field(default_factory=dict)
    started_at: str
    commit: str
    suite: str
    runs: int
    complete: bool
    outcomes: list[Outcome]


_ROWS: tuple[tuple[str, str, str | None], ...] = (
    ("Cases passed", "passed", None),
    ("Intent accuracy", "intent", "raw_intent"),
    ("Field exact match", "fields", "raw_fields"),
    ("**Cases with an invented value**", "invented_cases", "raw_invented_cases"),
    ("Clarification precision", "precision", None),
    ("Clarification recall", "recall", None),
    ("Unsupported requests refused", "refused", None),
    ("First answers that match the schema", "schema_valid", None),
)


def _rate(pair: tuple[int, int]) -> str:
    a, b = pair
    return f"{a}/{b} ({100 * a / b:.0f}%)" if b else "none"


def _numbers(s: Summary) -> list[str]:
    return [
        f"{s.latency_p50_ms} / {s.latency_p95_ms} ms",
        f"{s.prompt_tokens} / {s.completion_tokens}",
        f"{s.cost_microusd / 1_000_000:.4f}",
    ]


def _table(summaries: list[Summary]) -> list[str]:
    head = " | ".join(f"Run {i}" for i in range(1, len(summaries) + 1))
    lines = [f"| Metric | {head} |", "|---|" + "---|" * len(summaries)]
    for label, agent, model in _ROWS:
        for name, attribute in ((label, agent), (f"{label}, model alone", model)):
            if attribute is not None:
                cells = " | ".join(_rate(getattr(s, attribute)) for s in summaries)
                lines.append(f"| {name} | {cells} |")
    for i, label in enumerate(
        ("Latency per call, p50 / p95", "Tokens in / out", "Cost, USD")
    ):
        cells = " | ".join(_numbers(s)[i] for s in summaries)
        lines.append(f"| {label} | {cells} |")
    return lines


def _failures(cases: dict[str, Case], outcomes: list[Outcome]) -> list[str]:
    runs = Counter(o.case_id for o in outcomes)
    failed: dict[str, list[str]] = {}
    count: Counter[str] = Counter()
    for outcome in outcomes:
        found = score(cases[outcome.case_id], outcome)
        if not found.passed:
            count[outcome.case_id] += 1
            seen = failed.setdefault(outcome.case_id, [])
            seen += [p for p in found.problems if p not in seen]
    if not failed:
        return ["Every case passed in every run."]
    return [
        "| Case | Failed | What was wrong |",
        "|---|---|---|",
        *(
            f"| `{case}` | {count[case]} of {runs[case]} | {'; '.join(p.replace('|', '/') for p in problems)} |"
            for case, problems in failed.items()
        ),
    ]


def render(measurements: list[Measurement]) -> str:
    """Markdown for one or more measurements, scored with the suites as they are now."""
    lines: list[str] = []
    for m in measurements:
        prompts = sorted({p for o in m.outcomes for p in o.prompts})
        served = [s for s in m.served_models if s != m.model]
        facts = {
            "Provider": f"{m.provider} ({'local' if m.is_local else 'external'})",
            "Model": m.model
            + (f", served as {', '.join(served)}" if served else "")
            + (f", digest `{m.digest[:12]}`" if m.digest else ""),
            "Settings": ", ".join(f"{k} {v}" for k, v in m.settings.items()) or "none",
            "Started": m.started_at,
            "Code": f"`{m.commit}`",
            "Prompts": ", ".join(prompts) or "none",
            "Runs": str(m.runs)
            + ("" if m.complete else ", **incomplete: the cost limit was reached**"),
        }
        lines += [f"## {m.model} ({m.provider})", "", "| | |", "|---|---|"]
        lines += [f"| {k} | {v} |" for k, v in facts.items()] + [""]
        for suite in SUITES if m.suite == "all" else (m.suite,):
            cases = {c.id: c for c in load_suite(suite)}
            mine = [o for o in m.outcomes if o.case_id in cases]
            by_run = [[o for o in mine if o.run == run] for run in range(1, m.runs + 1)]
            summaries = [summarize(cases, outcomes) for outcomes in by_run if outcomes]
            if not summaries:
                continue
            lines += [f"### Suite `{suite}` ({len(cases)} cases)", ""]
            lines += [*_table(summaries), "", *_failures(cases, mine), ""]
    return "\n".join(lines)
