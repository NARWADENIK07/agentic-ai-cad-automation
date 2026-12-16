"""Clean-machine install test (F31): build the image, start the Compose stack, run the flagship plate and the examples.

    python scripts/clean_install_test.py            # needs Docker; writes docs/release/CLEAN_INSTALL_REPORT.md
    python scripts/clean_install_test.py --keep     # leave the stack running afterwards (for debugging)

"Clean" means: the container has no repository mount, no host Python and no host FreeCAD. It is built from the
Dockerfile, started from `docker-compose.yml` with a generated secret and a throwaway project name and port, and
removed (with its volumes) at the end. Nothing here touches a real deployment. A Windows or a bare-metal clean machine is
a different test and is not covered.
"""

from __future__ import annotations

import argparse
import json
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "docs" / "release" / "CLEAN_INSTALL_REPORT.md"


@dataclass
class Check:
    name: str
    ok: bool
    detail: str = ""


@dataclass
class Outcome:
    checks: list[Check] = field(default_factory=list)
    facts: dict[str, str] = field(default_factory=dict)
    commands: list[str] = field(default_factory=list)

    def add(self, name: str, ok: bool, detail: str = "") -> bool:
        self.checks.append(Check(name, ok, detail))
        return ok

    @property
    def passed(self) -> bool:
        return bool(self.checks) and all(c.ok for c in self.checks)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def sh(
    args: list[str],
    out: Outcome,
    *,
    timeout: float = 900.0,
    env_file: Path | None = None,
    check: bool = False,
) -> subprocess.CompletedProcess[str]:
    """Run a command (no shell); record it, with the secret file named but never printed."""
    out.commands.append(" ".join(args))
    done = subprocess.run(
        args,
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=timeout,
        stdin=subprocess.DEVNULL,
    )
    if check and done.returncode != 0:
        raise RuntimeError(
            f"{' '.join(args[:4])} failed: {(done.stderr or done.stdout)[-400:]}"
        )
    return done


def http_get(url: str, token: str | None = None) -> tuple[int, str]:
    request = urllib.request.Request(
        url, headers={"Authorization": f"Bearer {token}"} if token else {}
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as reply:
            return reply.status, reply.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")
    except OSError:
        return 0, ""


def run(keep: bool = False) -> Outcome:
    out = Outcome()
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    project = f"cadci{secrets.token_hex(3)}"
    port = free_port()
    with tempfile.TemporaryDirectory() as tmp:
        env_file = Path(tmp) / "ci.env"
        env_file.write_text(
            f"CADSTUDIO_AUTH_SECRET={secrets.token_urlsafe(48)}\nCADSTUDIO_PORT={port}\nCADSTUDIO_IMAGE_TAG=ci\n",
            encoding="utf-8",
        )
        compose = ["docker", "compose", "-p", project, "--env-file", str(env_file)]
        try:
            no_secret = sh(["docker", "compose", "-p", project, "config"], out)
            out.add(
                "Compose refuses to start without CADSTUDIO_AUTH_SECRET",
                no_secret.returncode != 0
                and "CADSTUDIO_AUTH_SECRET" in no_secret.stderr,
            )
            built = sh([*compose, "up", "-d", "--build"], out, check=False)
            if not out.add(
                "docker compose up -d --build",
                built.returncode == 0,
                (built.stderr or "")[-300:],
            ):
                return out
            base = f"http://127.0.0.1:{port}"
            deadline = time.monotonic() + 120
            while (
                time.monotonic() < deadline
                and http_get(f"{base}/api/v1/health")[0] != 200
            ):
                time.sleep(1)
            out.add(
                "API answers /api/v1/health",
                http_get(f"{base}/api/v1/health")[0] == 200,
            )
            status, page = http_get(f"{base}/")
            out.add("web app is served at /", status == 200 and "<div id=" in page)
            out.add(
                "a deep link returns the app shell",
                http_get(f"{base}/projects/x")[0] == 200,
            )
            who = sh([*compose, "exec", "-T", "api", "id", "-u"], out)
            out.add(
                "container runs as a non-root user",
                who.stdout.strip() not in ("", "0"),
                who.stdout.strip(),
            )
            mounts = sh(
                [
                    "docker",
                    "inspect",
                    f"{project}-api-1",
                    "--format",
                    "{{json .Mounts}}",
                ],
                out,
            )
            kinds = sorted(
                (m["Type"], m["Destination"]) for m in json.loads(mounts.stdout or "[]")
            )
            out.add(
                "no host folder is mounted except the provider file",
                all(
                    t == "volume" or d.endswith("model_providers.yaml")
                    for t, d in kinds
                ),
                str(kinds),
            )
            fc = sh(
                [*compose, "exec", "-T", "api", "cat", "/etc/freecad-package-version"],
                out,
            )
            out.facts["FreeCAD package in the image"] = fc.stdout.strip() or "unknown"
            image = sh(
                [
                    "docker",
                    "image",
                    "inspect",
                    "cadstudio-api:ci",
                    "--format",
                    "{{.Id}} {{.Size}}",
                ],
                out,
            )
            out.facts["Image id and size (bytes)"] = image.stdout.strip()
            out.facts["VERSION"] = version
            out.facts["Docker"] = sh(["docker", "--version"], out).stdout.strip()
            # the flagship plate through the HTTP API (workflow, approval, independent measurement)
            plate = sh(
                [sys.executable, "examples/mounting_plate/run.py", "--base-url", base],
                out,
                timeout=600,
            )
            out.add(
                "flagship plate runs through the API in the container (examples/mounting_plate)",
                plate.returncode == 0,
                (plate.stdout + plate.stderr)[-300:],
            )
            # the version the API reports
            tokens = sh(
                [
                    sys.executable,
                    "-c",
                    (
                        "import httpx,sys;c=httpx.Client(base_url=sys.argv[1]);b={'email':'example@cadstudio.invalid','password':'example-password-change-me'};"
                        "t=c.post('/api/v1/auth/login',json=b).json()['access_token'];print(c.get('/api/v1/diagnostics',headers={'Authorization':'Bearer '+t}).json()['version'])"
                    ),
                    base,
                ],
                out,
            )
            out.add(
                "/diagnostics reports the VERSION file",
                tokens.stdout.strip() == version,
                tokens.stdout.strip() or tokens.stderr[-200:],
            )
            version = sh(
                [
                    *compose,
                    "exec",
                    "-T",
                    "api",
                    "python",
                    "-c",
                    "from scripts.doctor import check_freecad; print(check_freecad().get('version', ''))",
                ],
                out,
            ).stdout.strip()
            out.facts["FreeCAD reported by the running container"] = (
                version or "unknown"
            )
            parts = version.split(".")
            old = (
                len(parts) >= 2
                and parts[0].isdigit()
                and parts[1].isdigit()
                and (int(parts[0]), int(parts[1])) < (1, 1)
            )
            for name in ("bracket", "two_part_assembly", "drawing_roundtrip"):
                done = sh(
                    [
                        *compose,
                        "exec",
                        "-T",
                        "api",
                        "python",
                        f"examples/{name}/run.py",
                        "--workspace",
                        f"/data/workspace/examples_{name}",
                    ],
                    out,
                    timeout=600,
                )
                text = done.stdout + done.stderr
                if old and name == "drawing_roundtrip":
                    # FreeCAD older than 1.1: the adapter must refuse drawings (ADR D-042); assemblies work from 1.0 (D-044).
                    out.add(
                        f"example {name} is refused cleanly on FreeCAD {version} (CAPABILITY_UNSUPPORTED)",
                        done.returncode != 0 and "CAPABILITY_UNSUPPORTED" in text,
                        text[-300:],
                    )
                else:
                    out.add(
                        f"example {name} passes on the image's FreeCAD {version}",
                        done.returncode == 0,
                        text[-300:],
                    )
        finally:
            if not keep:
                sh([*compose, "down", "-v", "--remove-orphans"], out)
                sh(["docker", "image", "rm", "-f", "cadstudio-api:ci"], out)
    return out


def write_report(out: Outcome) -> None:
    lines = [
        "# Clean install report",
        "",
        f"Run on {date.today().isoformat()} by `python scripts/clean_install_test.py` (F31). Result: **{'PASS' if out.passed else 'FAIL'}**.",
        "",
        "A throwaway Compose project (generated secret, free port, no repository mount) was built from the Dockerfile and removed afterwards.",
        "This is a Linux container test. **Not run:** Windows, macOS, a machine without Docker, the desktop package, PostgreSQL and Ollama profiles, a model server (the chat flagship needs one).",
        "",
        "## Facts",
        "",
        *[f"- {k}: `{v}`" for k, v in out.facts.items()],
        "",
        "## Checks",
        "",
        "| Check | Result |",
        "|---|---|",
        *[
            f"| {c.name} | {'pass' if c.ok else 'FAIL: ' + c.detail.replace('|', '/').replace(chr(10), ' ')[:200]} |"
            for c in out.checks
        ],
        "",
        "## Commands",
        "",
        "```text",
        *[c for c in out.commands if "AUTH_SECRET" not in c],
        "```",
        "",
    ]
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--keep", action="store_true", help="leave the stack running")
    parser.add_argument("--no-report", action="store_true")
    args = parser.parse_args(argv)
    outcome = run(keep=args.keep)
    for c in outcome.checks:
        print(
            ("PASS " if c.ok else "FAIL ")
            + c.name
            + ("" if c.ok else f"  [{c.detail[:200]}]")
        )
    if not args.no_report:
        write_report(outcome)
        print(f"wrote {REPORT.relative_to(ROOT)}")
    return 0 if outcome.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
