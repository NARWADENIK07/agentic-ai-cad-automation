"""Generate docs/build-map/data.js, the data of the build map, from docs/plan/PROGRESS.md (CH-10).

    python scripts/gen_build_map.py          # write the file and copy the pictures
    python scripts/gen_build_map.py --check  # exit 1 if anything is stale

Open ``docs/build-map/index.html`` in a browser to see the map. What is built, in progress or planned comes only from
PROGRESS.md: the ledger, and the state words of the chores in Open issues. ``docs/build-map/content.json`` holds the
plain words. A feature or chore without words there is still shown, with its name from PROGRESS.md. The pre-commit hook
runs this script when one of its sources is in the commit, so finishing a feature updates the map.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
PROGRESS = "docs/plan/PROGRESS.md"
CONTENT = "docs/build-map/content.json"
TARGET = "docs/build-map/data.js"
PICTURES = "docs/build-map/img"
SCREENSHOTS = "apps/web/e2e/__screenshots__"
STATUSES = ("NOT_STARTED", "IN_PROGRESS", "DONE", "BLOCKED", "SKIPPED")

DATE = re.compile(r"\d{4}-\d\d-\d\d")
FINISHED = re.compile(r"(?:DONE|RESOLVED|FIXED|CLOSED)\b", re.IGNORECASE)
RUNNING = re.compile(r"IN PROGRESS\b", re.IGNORECASE)


class MapError(ValueError):
    """A source of the build map cannot be read. The message says where."""


def _cells(row: str) -> list[str]:
    return [c.strip() for c in re.split(r"(?<!\\)\|", row.strip().strip("|"))]


def _section(progress: str, title: str) -> str:
    match = re.search(
        rf"^## {re.escape(title)}$(.*?)(?=^## |\Z)", progress, re.MULTILINE | re.DOTALL
    )
    if match is None:
        raise MapError(f"{PROGRESS}: section '## {title}' is missing")
    return match[1]


def read_ledger(progress: str) -> list[dict[str, Any]]:
    """The rows of the Ledger table, in the order of the file."""
    out: list[dict[str, Any]] = []
    for row in _section(progress, "Ledger").splitlines():
        if not re.match(r"\| F\d+ \|", row):
            continue
        cells = _cells(row)
        if len(cells) < 7:
            raise MapError(f"{PROGRESS}: ledger row {cells[0]} has too few columns")
        link = re.match(r"\[(.+?)\]\(features/(.+?\.md)\)", cells[1])
        phase = re.match(r"(\d+) (.+)", cells[2])
        if link is None or phase is None:
            raise MapError(f"{PROGRESS}: ledger row {cells[0]} has no link or phase")
        if cells[5] not in STATUSES:
            raise MapError(
                f"{PROGRESS}: {cells[0]} has the status '{cells[5]}', allowed: {', '.join(STATUSES)}"
            )
        date = DATE.search(cells[6])
        out.append(
            {
                "id": cells[0],
                "title": re.sub(r"\s*\(Milestone .+?\)", "", link[1]),
                "spec": link[2],
                "phase": int(phase[1]),
                "phase_title": phase[2],
                "needs": re.findall(r"F\d+", cells[3]),
                "status": cells[5],
                "date": date[0] if date else None,
            }
        )
    if not out:
        raise MapError(f"{PROGRESS}: the ledger has no feature rows")
    known = {f["id"] for f in out}
    for feature in out:
        if missing := set(feature["needs"]) - known:
            raise MapError(
                f"{PROGRESS}: {feature['id']} needs unknown {sorted(missing)}"
            )
    return out


def read_issues(progress: str) -> dict[str, dict[str, Any]]:
    """Open issues by id. Done: the text or the planned fix starts with DONE, RESOLVED, Fixed or Closed. In progress:
    the text starts with IN PROGRESS. Everything else is open."""
    out: dict[str, dict[str, Any]] = {}
    for row in _section(progress, "Open issues and tech debt").splitlines():
        if not row.startswith("| ") or len(cells := _cells(row)) != 4:
            continue
        text = cells[1].replace("**", "").strip()
        plan = cells[3].replace("**", "").strip()
        dated = FINISHED.match(text)
        date = DATE.search(text) if dated else None
        state = (
            "done"
            if dated or FINISHED.match(plan)
            else "active"
            if RUNNING.match(text)
            else "open"
        )
        out[cells[0]] = {
            "state": state,
            "date": date[0] if date else None,
            "text": text,
            "severity": cells[2],
            "plan": plan,
        }
    return out


def _first_sentence(text: str) -> str:
    """The first sentence of an issue after its state word and the bracket with branch and approval."""
    plain = re.sub(r"^IN PROGRESS\s*(\(.*?\))?[.:]?\s*", "", text).replace("`", "")
    return re.split(r"(?<=[.!?])\s", plain, maxsplit=1)[0][:200]


def _steps(
    track: dict[str, Any],
    features: dict[str, dict[str, Any]],
    issues: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    out = []
    for step in track["steps"]:
        states: list[tuple[str, str | None]] = []
        for ref in step.get("refs", []):
            if ref in features:
                status = features[ref]["status"]
                states.append(
                    (
                        {"DONE": "done", "IN_PROGRESS": "active"}.get(status, "open"),
                        features[ref]["date"],
                    )
                )
            elif ref in issues:
                states.append((issues[ref]["state"], issues[ref]["date"]))
            else:
                raise MapError(f"{CONTENT}: step '{step['title']}' names unknown {ref}")
        shown = {k: v for k, v in step.items() if k not in ("refs", "done")}
        if step.get("done"):
            shown |= {"state": "done", "date": step["done"]}
        elif states and all(s == "done" for s, _ in states):
            shown |= {
                "state": "done",
                "date": max((d for _, d in states if d), default=None),
            }
        else:
            started = any(s in ("active", "done") for s, _ in states)
            shown |= {"state": "active" if started else "waiting", "date": None}
        out.append(shown)
    for step in out:
        if step["state"] == "waiting":
            step["state"] = "next"
            break
    return out


def build(progress: str, content: dict[str, Any]) -> dict[str, Any]:
    """Everything the page shows. Same input, same output: no clock and no git."""
    ledger = read_ledger(progress)
    issues = read_issues(progress)
    by_id = {f["id"]: f for f in ledger}
    closed = {f["id"] for f in ledger if f["status"] in ("DONE", "SKIPPED")}
    done = [f for f in ledger if f["status"] == "DONE"]

    track = content["track"]
    steps = _steps(track, by_id, issues)
    open_track = any(s["state"] != "done" for s in steps)
    now = [f["id"] for f in ledger if f["status"] == "IN_PROGRESS"]
    if open_track:
        refs = [r for s in track["steps"] for r in s.get("refs", [])]
        now += [r for r in refs if r in by_id and r not in closed and r not in now]
    if (
        not now and not open_track
    ):  # the rule of /start-feature: the first one whose needs are closed
        ready = (
            f["id"]
            for f in ledger
            if f["status"] == "NOT_STARTED" and closed.issuperset(f["needs"])
        )
        now = [first] if (first := next(ready, None)) else []

    words = content["features"]
    features = []
    for f in ledger:
        own = words.get(f["id"], {})
        state = {"DONE": "built", "SKIPPED": "skipped", "BLOCKED": "blocked"}.get(
            f["status"], "now" if f["id"] in now else "later"
        )
        features.append(
            {
                "id": f["id"],
                "phase": f["phase"],
                "state": state,
                "active": f["status"] == "IN_PROGRESS",
                "date": f["date"],
                "name": own.get("name", f["title"]),
                "text": own.get("text", ""),
                "size": own.get("size"),
                "needs": f["needs"],
                "unlocks": [g["id"] for g in ledger if f["id"] in g["needs"]],
                "spec": f["spec"],
            }
        )

    phases = []
    for number in sorted({f["phase"] for f in ledger}):
        members = [f for f in ledger if f["phase"] == number]
        own = content["phases"].get(str(number), {})
        title = own.get("title", members[0]["phase_title"])
        phases.append(
            {
                "number": number,
                "short": own.get("short", title),
                "title": title,
                "text": own.get("text", ""),
                "built": sum(f["status"] == "DONE" for f in members),
                "total": len(members),
            }
        )

    order = [f["id"] for f in sorted(done, key=lambda f: (f["date"] or "", f["id"]))]
    order += now
    order += [f["id"] for f in ledger if f["id"] not in closed and f["id"] not in now]

    used = {r for s in track["steps"] for r in s.get("refs", [])}
    chores = [
        {"id": key, "text": _first_sentence(issue["text"])}
        for key, issue in issues.items()
        if issue["state"] == "active" and key not in used
    ]
    rank = {"high": 0, "medium": 1, "low": 2}
    problems = [
        {
            "text": p["text"],
            "severity": issues[p["issue"]]["severity"],
            "plan": issues[p["issue"]]["plan"],
        }
        for p in content["problems"]
        if issues.get(p["issue"], {"state": "done"})["state"] != "done"
    ]
    problems.sort(key=lambda p: rank.get(p["severity"], 3))

    names = {f["id"]: f["name"] for f in features}
    upcoming = next((s for s in steps if s["state"] == "next"), None)
    if upcoming is not None:
        following = upcoming["short"]
    else:
        following = names[now[0]] if now else None
    dates = [x["date"] for x in [*done, *steps, *issues.values()]]
    return {
        "product": content["product"],
        "repository": content["repository"],
        "intro": content["intro"],
        "updated": max(d for d in dates if d),
        "counts": {
            "built": len(done),
            "total": len(ledger),
            "skipped": sum(f["status"] == "SKIPPED" for f in ledger),
        },
        "next": following,
        "phases": phases,
        "features": features,
        "order": order,
        "track": {
            "open": open_track,
            "title": track["title"],
            "text": track["text"],
            "steps": steps,
        },
        "chores": chores,
        "problems": problems,
        "built": content["built"],
        "later": content["later"],
        "limits": [
            limit
            for limit in content["limits"]
            if not closed.issuperset(limit["until"])
        ],
        "decisions": [d for d in content["decisions"] if d["before"] not in closed],
    }


def render(data: dict[str, Any]) -> str:
    """JavaScript, not JSON, because a page opened from disk may not fetch files. One line per item, for short diffs."""

    def dump(value: Any) -> str:
        text = json.dumps(value, ensure_ascii=False)
        return text.replace("</", "<\\/")

    lines = [
        "// Generated by `python scripts/gen_build_map.py` from docs/plan/PROGRESS.md. Do not edit by hand.",
        "window.BUILD_MAP = {",
    ]
    for key, value in data.items():
        if isinstance(value, list) and value and isinstance(value[0], dict):
            lines.append(f"{dump(key)}: [")
            lines += [f"  {dump(item)}," for item in value]
            lines.append("],")
        else:
            lines.append(f"{dump(key)}: {dump(value)},")
    return "\n".join([*lines, "};", ""])


def outputs(root: Path = ROOT) -> dict[Path, bytes]:
    """Every generated file with the bytes it should have."""
    progress = (root / PROGRESS).read_text(encoding="utf-8")
    content = json.loads((root / CONTENT).read_text(encoding="utf-8"))
    out = {root / TARGET: render(build(progress, content)).encode()}
    for picture in content["built"]["pictures"]:
        for theme in ("light", "dark"):
            source = root / SCREENSHOTS / picture["source"].format(theme=theme)
            target = root / PICTURES / f"{picture['name']}-{theme}.png"
            out[target] = source.read_bytes()
    return out


def stale(root: Path = ROOT) -> list[Path]:
    return [
        path
        for path, wanted in outputs(root).items()
        if not path.is_file()
        or path.read_bytes().replace(b"\r\n", b"\n") != wanted.replace(b"\r\n", b"\n")
    ]


def main(argv: list[str] | None = None, root: Path = ROOT) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="only report stale files")
    args = parser.parse_args(argv)
    try:
        old = stale(root)
        if not args.check:
            wanted = outputs(root)
            for path in old:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(wanted[path])
    except (MapError, OSError, KeyError, json.JSONDecodeError) as exc:
        print(f"build map: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    for path in old:
        word = "stale" if args.check else "written"
        print(f"{word}: {path.relative_to(root).as_posix()}")
    if not old:
        print("build map is up to date")
    return 1 if args.check and old else 0


if __name__ == "__main__":
    raise SystemExit(main())
