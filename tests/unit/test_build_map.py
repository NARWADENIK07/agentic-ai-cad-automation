"""CH-10: the build map (docs/build-map) follows docs/plan/PROGRESS.md by itself."""

import json
import os
import re
import shutil
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import gen_build_map as gen  # noqa: E402

CONTENT = json.loads((ROOT / gen.CONTENT).read_text(encoding="utf-8"))

LEDGER = """# PROGRESS

## Ledger

| ID | Feature | Phase | Depends on | Spec | Status | Done on | Commit | Tests |
|---|---|---|---|---|---|---|---|---|
| F00 | [Base](features/F00_base.md) | 1 Core | — | detailed | DONE | 2026-01-02 | x | y |
| F01 | [Next one (Milestone M1)](features/F01_next.md) **(M1)** | 1 Core | F00 | outline | {f01} | {f01_date} | | |
| F02 | [Skipped one](features/F02_skip.md) | 2 More | F00 | outline | SKIPPED | 2026-01-03 | | |
| F03 | [Last one](features/F03_last.md) | 2 More | F01, F02 | outline | NOT_STARTED | | | |

## Open issues and tech debt

| Found in | Issue | Severity | Planned fix |
|---|---|---|---|
| CH-1 | {ch1} | high | soon |
| CH-2 | **IN PROGRESS** (branch `chore/x`, approved). The tests are slow. More text. | low | waits |

## Milestones
"""


def small_plan(
    f01: str = "NOT_STARTED", f01_date: str = "", ch1: str = "A fault."
) -> str:
    return LEDGER.format(f01=f01, f01_date=f01_date, ch1=ch1)


def small_content() -> dict:
    return {
        "product": "P",
        "repository": "https://example.invalid/p",
        "intro": "I",
        "phases": {"1": {"short": "Core", "title": "Core", "text": "T"}},
        "features": {"F00": {"name": "Base", "text": "The base."}},
        "built": {"pictures": []},
        "track": {
            "title": "Track",
            "text": "T",
            "steps": [
                {"title": "By hand", "done": "2026-01-01"},
                {"title": "Chore", "short": "the chore", "refs": ["CH-1"]},
                {"title": "Feature", "short": "the feature", "refs": ["F01"]},
            ],
        },
        "problems": [{"issue": "CH-1", "text": "It breaks."}],
        "limits": [{"text": "No F01.", "until": ["F01"]}],
        "later": {},
        "decisions": [{"text": "Choose.", "before": "F01"}],
    }


def states(data: dict) -> dict[str, str]:
    return {f["id"]: f["state"] for f in data["features"]}


def test_the_committed_map_is_up_to_date():
    old = [p.relative_to(ROOT).as_posix() for p in gen.stale()]
    assert not old, f"run: python scripts/gen_build_map.py  (stale: {old})"


def test_the_map_shows_every_ledger_row_with_its_status():
    progress = (ROOT / gen.PROGRESS).read_text(encoding="utf-8")
    ledger = gen.read_ledger(progress)
    data = gen.build(progress, CONTENT)
    shown = states(data)
    assert list(shown) == [f["id"] for f in ledger]
    assert {i for i, s in shown.items() if s == "built"} == {
        f["id"] for f in ledger if f["status"] == "DONE"
    }
    assert data["counts"]["built"] == list(shown.values()).count("built")
    assert sorted(data["order"]) == sorted(
        i for i, s in shown.items() if s != "skipped"
    )


def test_every_spec_link_of_the_map_exists():
    progress = (ROOT / gen.PROGRESS).read_text(encoding="utf-8")
    for feature in gen.read_ledger(progress):
        assert (ROOT / "docs/plan/features" / feature["spec"]).is_file(), feature["id"]


def test_finishing_a_feature_moves_it_to_built_and_everything_follows():
    before = gen.build(small_plan(), small_content())
    assert states(before) == {
        "F00": "built",
        "F01": "now",
        "F02": "skipped",
        "F03": "later",
    }
    assert before["next"] == "the chore" and before["limits"] and before["decisions"]

    after = gen.build(
        small_plan("DONE", "2026-02-03", "**DONE 2026-02-01** (branch). A fault."),
        small_content(),
    )
    assert states(after)["F01"] == "built" and after["counts"]["built"] == 2
    assert after["updated"] == "2026-02-03"
    assert [s["state"] for s in after["track"]["steps"]] == ["done"] * 3
    assert after["track"]["steps"][1]["date"] == "2026-02-01"
    assert after["limits"] == after["decisions"] == after["problems"] == []


def test_when_the_track_is_finished_the_next_ready_feature_is_shown():
    data = gen.build(
        small_plan("DONE", "2026-02-03", "**DONE 2026-02-01**. A fault."),
        small_content(),
    )
    assert data["track"]["open"] is False
    assert states(data)["F03"] == "now" and data["next"] == "Last one"


def test_a_track_whose_features_are_done_does_not_take_the_next_feature():
    content = small_content()
    content["track"]["steps"].append({"title": "Film it", "short": "film it"})
    data = gen.build(
        small_plan("DONE", "2026-02-03", "**DONE 2026-02-01**. A fault."), content
    )
    assert data["track"]["open"] and data["next"] == "film it"
    assert states(data)["F03"] == "later"


def test_work_in_progress_and_the_first_waiting_step_are_marked():
    data = gen.build(small_plan("IN_PROGRESS"), small_content())
    assert [s["state"] for s in data["track"]["steps"]] == ["done", "next", "active"]
    assert next(f for f in data["features"] if f["id"] == "F01")["active"]
    assert data["chores"] == [{"id": "CH-2", "text": "The tests are slow."}]


def test_an_issue_is_done_when_only_its_planned_fix_says_so():
    row = "| CH-1 | A fault. | high | soon |"
    assert row in small_plan()
    data = gen.build(
        small_plan().replace(row, "| CH-1 | A fault of 2026-01-01. | - | done |"),
        small_content(),
    )
    assert data["track"]["steps"][1] | {"text": ""} == {
        "title": "Chore",
        "short": "the chore",
        "text": "",
        "state": "done",
        "date": None,
    }
    assert data["problems"] == []


def test_a_feature_without_plain_words_is_shown_with_its_ledger_title():
    feature = gen.build(small_plan(), small_content())["features"][1]
    assert feature["name"] == "Next one" and feature["text"] == ""


@pytest.mark.parametrize(
    ("progress", "message"),
    [
        (small_plan("PARKED"), "F01 has the status 'PARKED'"),
        (small_plan().replace("F01, F02", "F09"), "F03 needs unknown"),
        ("# empty", "'## Ledger' is missing"),
    ],
)
def test_a_plan_that_cannot_be_read_is_refused_with_the_place(progress, message):
    with pytest.raises(gen.MapError, match=message):
        gen.build(progress, small_content())


def test_text_from_the_plan_cannot_end_the_script_element():
    data = gen.build(small_plan().replace("Last one", "</script>"), small_content())
    assert "</script>" not in gen.render(data)


def latest_today() -> date:
    """The day in the earliest time zone (UTC+14): a row closed in the morning in India must not fail in CI (UTC)."""
    return datetime.now(timezone(timedelta(hours=14))).date()


def date_faults(progress: str) -> list[str]:
    """Closing dates of the plan that cannot be right: future, malformed, out of order, or against the status."""
    today = latest_today()
    faults: list[str] = []

    def read(row: str, text: str) -> date | None:
        try:
            if not re.fullmatch(r"\d{4}-\d\d-\d\d", text):
                raise ValueError
            day = date.fromisoformat(text)
        except ValueError:
            faults.append(f"{row}: malformed date '{text}'")
            return None
        if day > today:
            faults.append(f"{row}: {day} is in the future")
        return day

    closed: dict[str, date] = {}
    needs = {f["id"]: f["needs"] for f in gen.read_ledger(progress)}
    for line in gen._section(progress, "Ledger").splitlines():
        cells = gen._cells(line)
        if cells[0] not in needs:
            continue
        name, status, done_on = cells[0], cells[5], cells[6]
        if (status in ("DONE", "SKIPPED")) != bool(done_on):
            faults.append(f"{name}: {status} does not agree with the date '{done_on}'")
        if done_on and (day := read(name, done_on)):
            closed[name] = day
    for name, day in closed.items():
        for need in needs[name]:
            if need in closed and closed[need] > day:
                faults.append(f"{name}: out of order, closed before {need}")

    for line in gen._section(progress, "Open issues and tech debt").splitlines():
        cells = gen._cells(line)
        if len(cells) != 4:
            continue
        text = cells[1].replace("**", "").strip()
        word = gen.FINISHED.match(text)
        if word and word[0].isupper():  # a closed row: the date follows the word
            found = re.match(r"(?: on)? (\d[\w/-]*)", text[word.end() :])
            if found is None:
                faults.append(f"{cells[0]}: {word[0]} without a date")
            else:
                read(cells[0], found[1])
        elif word and (
            found := gen.DATE.search(text)
        ):  # "Fixed in ...": what the map reads
            read(cells[0], found[0])
    return faults


@pytest.mark.skipif(shutil.which("python3") is None, reason="the hook calls python3")
def test_the_commit_hook_puts_the_new_map_into_the_same_commit(tmp_path):
    def git(*args: str) -> str:
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        run = subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            env=env,
        )
        assert run.returncode == 0, run.stderr
        return run.stdout

    for name in (gen.PROGRESS, gen.CONTENT, ".githooks/pre-commit"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / name, tmp_path / name)
    shutil.copytree(ROOT / gen.SCREENSHOTS, tmp_path / gen.SCREENSHOTS)
    (tmp_path / "scripts").mkdir()
    for name in ("gen_build_map.py", "check_growth.py"):
        shutil.copy(ROOT / "scripts" / name, tmp_path / "scripts" / name)
    git("init", "-q")
    git("config", "core.hooksPath", ".githooks")
    git("add", ".")
    git("commit", "-qm", "start")
    assert gen.TARGET in git("ls-files")

    progress = tmp_path / gen.PROGRESS
    text = progress.read_text(encoding="utf-8")
    assert date_faults(text) == []
    newest = re.search(r'"updated": "(.+?)"', git("show", f"HEAD:{gen.TARGET}"))
    assert newest is not None
    newest_day = date.fromisoformat(newest[1])
    assert newest_day <= latest_today()  # content.json has dates too
    closed_on = (newest_day + timedelta(days=1)).isoformat()
    open_feature = next(
        f for f in gen.read_ledger(text) if f["status"] == "NOT_STARTED"
    )
    lines = text.split("\n")
    row = next(
        i
        for i, line in enumerate(lines)
        if line.startswith(f"| {open_feature['id']} | [")
    )
    lines[row] = re.sub(
        r"\| NOT_STARTED \|[^|]*\|", f"| DONE | {closed_on} |", lines[row]
    )
    progress.write_text("\n".join(lines), encoding="utf-8")
    git("add", gen.PROGRESS)
    git("commit", "-qm", "feature done")
    assert gen.TARGET in git("show", "--name-only", "--format=", "HEAD")
    assert f'"updated": "{closed_on}"' in git("show", f"HEAD:{gen.TARGET}")
