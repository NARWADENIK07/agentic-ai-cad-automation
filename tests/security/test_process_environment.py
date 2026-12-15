"""F30-01: a CAD process must not inherit the server's secrets.

The executor hands the child an environment. These tests set secret-looking variables in the server process and
assert that none of them reach the launcher. A fake launcher stands in for FreeCAD (no process starts).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cad_engine.executor.primitives import REQUEST_ENV_VAR, PrimitiveExecutor
from cad_engine.executor.process import LaunchResult

SECRETS = {
    "CADSTUDIO_AUTH_SECRET": "sig-secret-value",
    "CADSTUDIO_DATABASE_URL": "postgresql://user:dbpass@db/cad",
    "ANTHROPIC_API_KEY": "sk-ant-secret-value",
    "OPENAI_API_KEY": "sk-openai-secret-value",
    "ONSHAPE_ACCESS_KEY": "onshape-access-value",
    "ONSHAPE_SECRET_KEY": "onshape-secret-value",
    "AWS_SECRET_ACCESS_KEY": "aws-secret-value",
    "GITHUB_TOKEN": "ghp_secret_value",
}


class SpyLauncher:
    def __init__(self) -> None:
        self.env: dict[str, str] | None = None

    def launch(self, command, *, env, cwd, timeout_seconds):  # noqa: ANN001, ANN201
        self.env = dict(env)
        # no response file: the executor reports a failed process, which is fine for this test
        return LaunchResult(1, "", "", False, 0.0)


def run_with_secrets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    for key, value in SECRETS.items():
        monkeypatch.setenv(key, value)
    fake_cmd = tmp_path / "freecadcmd"
    fake_cmd.write_text("")
    spy = SpyLauncher()
    PrimitiveExecutor(tmp_path / "ws", freecad_cmd=fake_cmd, launcher=spy).execute(
        "create_sphere", {"radius": {"value": 5, "unit": "mm"}}
    )
    assert spy.env is not None, "the launcher was never called"
    return spy.env


def test_server_secrets_do_not_reach_the_cad_process(tmp_path, monkeypatch):
    env = run_with_secrets(tmp_path, monkeypatch)
    leaked = sorted(k for k in SECRETS if k in env)
    assert leaked == [], f"secrets inherited by the CAD process: {leaked}"
    assert not any(v in " ".join(env.values()) for v in SECRETS.values())


def test_the_cad_process_still_gets_what_it_needs(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    env = run_with_secrets(tmp_path, monkeypatch)
    assert Path(env[REQUEST_ENV_VAR]).name == "request.json" or json.loads(Path(env[REQUEST_ENV_VAR]).read_text())
    assert env.get("PATH")
