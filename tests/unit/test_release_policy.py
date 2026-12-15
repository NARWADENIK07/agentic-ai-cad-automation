"""Release policy files (F31): telemetry guard, user docs, release checklist."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ANALYTICS = {
    "sentry-sdk",
    "sentry_sdk",
    "posthog",
    "mixpanel",
    "segment-analytics-python",
    "analytics-python",
    "amplitude-analytics",
    "datadog",
    "ddtrace",
    "newrelic",
    "opentelemetry-exporter-otlp",
    "rollbar",
    "bugsnag",
    "honeycomb-beeline",
    "logrocket",
    "@sentry/browser",
    "@sentry/react",
    "posthog-js",
    "mixpanel-browser",
    "@amplitude/analytics-browser",
    "react-ga",
    "react-ga4",
    "@datadog/browser-rum",
    "@segment/analytics-next",
    "logrocket",
}
DOCS = [
    ROOT / "docs" / "user" / "QUICK_START.md",
    ROOT / "docs" / "user" / "USER_GUIDE.md",
    ROOT / "docs" / "user" / "TROUBLESHOOTING.md",
    ROOT / "docs" / "user" / "KNOWN_LIMITATIONS.md",
    ROOT / "docs" / "release" / "RELEASE_CHECKLIST.md",
    ROOT / "docs" / "release" / "TELEMETRY.md",
    ROOT / "docs" / "release" / "VERSIONING.md",
    ROOT / "examples" / "README.md",
]
MARKER = re.compile(
    r"<!--\s*(run(?::\s*(\w+))?|no-run:\s*[^>]+?)\s*-->\s*\n```(?:bash|sh)\n(.*?)```",
    re.S,
)
FENCE = re.compile(r"```(?:bash|sh)\n(.*?)```", re.S)


def test_no_analytics_package_in_any_requirements_file_or_the_web_app() -> None:
    found: list[str] = []
    for req in ROOT.glob("requirements*.txt"):
        for line in req.read_text(encoding="utf-8").splitlines():
            name = (
                re.split(r"[=<>\[; ]", line.strip(), maxsplit=1)[0]
                .lower()
                .replace("_", "-")
            )
            if name in {a.lower().replace("_", "-") for a in ANALYTICS}:
                found.append(f"{req.name}: {name}")
    package = json.loads(
        (ROOT / "apps" / "web" / "package.json").read_text(encoding="utf-8")
    )
    for section in ("dependencies", "devDependencies"):
        found += [
            f"package.json: {n}"
            for n in package.get(section, {})
            if n.lower() in {a.lower() for a in ANALYTICS}
        ]
    assert found == [], (
        "analytics packages need docs/release/TELEMETRY.md and this test changed together"
    )


def test_the_guard_would_catch_a_package() -> None:
    assert "sentry-sdk" in {a.lower() for a in ANALYTICS}


def test_every_shell_block_in_the_docs_is_executed_or_says_why_not() -> None:
    for doc in DOCS:
        text = doc.read_text(encoding="utf-8")
        blocks = len(FENCE.findall(text))
        marked = len(MARKER.findall(text))
        assert blocks == marked, (
            f"{doc.name}: {blocks - marked} shell block(s) without a <!-- run --> or <!-- no-run: reason --> marker"
        )


def _runnable(kind: str | None) -> list[tuple[Path, str]]:
    out = []
    for doc in DOCS:
        for tag, which, body in MARKER.findall(doc.read_text(encoding="utf-8")):
            if tag.startswith("run") and (which or None) == kind:
                for line in body.splitlines():
                    line = line.strip()
                    if line and not line.startswith("#"):
                        out.append((doc, line.split("  #")[0].strip()))
    return out


def _execute(doc: Path, line: str) -> None:
    command = (
        line.replace("python ", f"{sys.executable} ", 1)
        if line.startswith("python ")
        else line
    )
    assert line.startswith("python "), (
        f"{doc.name}: only python commands may be marked run: {line}"
    )
    done = (
        subprocess.run(
            command.split() if '"' not in command else None,
            shell=False,
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=900,
        )
        if '"' not in command
        else None
    )
    if done is None:  # a `python -c "..."` one-liner: split the way a shell would
        import shlex

        done = subprocess.run(
            shlex.split(command), cwd=ROOT, capture_output=True, text=True, timeout=900
        )
    assert done.returncode == 0, (
        f"{doc.name}: `{line}` exited {done.returncode}: {(done.stdout + done.stderr)[-300:]}"
    )


@pytest.mark.parametrize("doc,line", _runnable(None), ids=lambda v: str(v)[-60:])
def test_docs_commands_marked_run(doc: Path, line: str) -> None:
    _execute(doc, line)


@pytest.mark.freecad
@pytest.mark.parametrize("doc,line", _runnable("freecad"), ids=lambda v: str(v)[-60:])
def test_docs_commands_marked_run_freecad(doc: Path, line: str) -> None:
    _execute(doc, line)


def test_relative_links_in_the_docs_resolve() -> None:
    link = re.compile(r"\]\(([^)#\s]+)(?:#[^)]*)?\)")
    for doc in DOCS:
        for target in link.findall(doc.read_text(encoding="utf-8")):
            if target.startswith(("http://", "https://", "mailto:")):
                continue
            assert (doc.parent / target).exists(), f"{doc.name}: broken link {target}"


def test_the_release_checklist_names_the_version_policy_and_a_known_not_run_section() -> (
    None
):
    text = (ROOT / "docs" / "release" / "RELEASE_CHECKLIST.md").read_text(
        encoding="utf-8"
    )
    assert (
        "Known not run" in text
        and "clean_install_test.py" in text
        and "KNOWN_LIMITATIONS" in text
    )
