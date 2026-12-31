"""F39 step 2: the command line of the measurement, with a made-up model server. The held-out requests are not opened."""

from __future__ import annotations

import json

import httpx
import pytest
from test_practice_drafts import CASES, QUOTES, _draft

from agent_core.eval import part_main as pm
from agent_core.eval.part_runner import Refused

DIGESTS = {"llama3.1:8b": "46e0c10c039e00", "qwen3:14b": "bdbd181c33f200"}
BY_REQUEST = {c.request: _draft(n, c) for n, c in CASES.items() if n in QUOTES}


class FakeServer:
    def __init__(self) -> None:
        self.digests, self.loaded, self.on_card = dict(DIGESTS), ["llama3.1:8b"], True
        self.sent: list[dict] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/version":
            return httpx.Response(200, json={"version": "0.0"})
        if path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": n, "digest": d} for n, d in self.digests.items()]})  # fmt: skip
        if path == "/api/ps":
            size = 10 if self.on_card else 5
            return httpx.Response(200, json={"models": [{"name": n, "size": 10, "size_vram": size} for n in self.loaded]})  # fmt: skip
        body = json.loads(request.content)
        if path == "/api/generate":
            self.loaded = [body["model"]]
            return httpx.Response(200, json={})
        self.sent.append(body)
        text = body["messages"][1]["content"].split("\n")[1]
        answer = BY_REQUEST.get(text) or {"features": [], "values": [], "choices": [], "not_expressible": [text]}  # fmt: skip
        return httpx.Response(200, json={"message": {"content": json.dumps(answer)}, "eval_count": 9, "prompt_eval_count": 99})  # fmt: skip


@pytest.fixture
def fake(monkeypatch):
    fake = FakeServer()
    real = pm.OllamaProvider
    monkeypatch.setattr(pm, "OllamaProvider", lambda **k: real(**k, transport=httpx.MockTransport(fake)))  # fmt: skip
    return fake


def go(fake: FakeServer, root, *args: str) -> int:
    server = pm.Server(transport=httpx.MockTransport(fake))
    return pm.main(list(args), root=root, server=server)


RUN = ("run", "--set", "practice", "--prompt", "1", "--model")


def test_a_practice_run_from_the_command_line(fake, tmp_path, capsys):
    assert go(fake, tmp_path, *RUN, "qwen3:14b", "--think", "off", "--runs", "2") == 0
    shown = capsys.readouterr().out
    assert "| Valid plans of the complete requests | 15 of 15 (80 to 100%) | 15 of 15 (80 to 100%) |" in shown  # fmt: skip
    assert "Correct refusals | 4 of 4" in shown and "thinking off, prompt v1" in shown
    assert len(fake.sent) == 60
    assert all(b["think"] is False and b["options"] == {"temperature": 0.0, "num_ctx": 16384, "seed": 39, "num_predict": 4096} for b in fake.sent)  # fmt: skip
    (folder,) = tmp_path.iterdir()
    record = json.loads((folder / "run.json").read_text())
    assert record["checksums"]["digest of qwen3:14b"] == DIGESTS["qwen3:14b"]
    assert {"commit", "server_version", "settings", "model", "set"} <= record.keys()
    assert (folder / "report.md").read_text().strip() in shown
    assert go(fake, tmp_path, "resume", str(folder)) == 0 and len(fake.sent) == 60
    assert go(fake, tmp_path, "report", str(folder), "--score-again") == 0


def test_llama_is_not_sent_the_thinking_switch(fake, tmp_path):
    assert go(fake, tmp_path, *RUN, "llama3.1:8b") == 0
    assert all("think" not in b for b in fake.sent)
    assert go(fake, tmp_path, *RUN, "llama3.1:8b", "--think", "on") == 2
    assert go(fake, tmp_path, *RUN, "qwen3:14b") == 2


def test_other_models_and_servers_are_refused(fake, tmp_path):
    with pytest.raises(SystemExit):
        go(fake, tmp_path, *RUN, "gpt-oss:120b-cloud")
    with pytest.raises(Refused):
        pm.Server("http://gpu.example.com:11434")


@pytest.mark.parametrize("fault", ["digest", "missing", "memory", "busy"])
def test_a_model_that_is_not_as_decided_stops_before_the_first_request(fault, fake, tmp_path, capsys):  # fmt: skip
    if fault == "digest":
        fake.digests["llama3.1:8b"] = "other"
    elif fault == "missing":
        del fake.digests["llama3.1:8b"]
    elif fault == "memory":
        fake.on_card = False
    else:
        fake.loaded = ["someone:7b"]
    assert go(fake, tmp_path, *RUN, "llama3.1:8b") == 2
    assert "Refused" in capsys.readouterr().out and not fake.sent


def test_the_held_out_set_is_not_opened_without_a_freeze(fake, tmp_path, monkeypatch, capsys):  # fmt: skip
    """A made-up file stands in for the held-out requests."""
    held = tmp_path / "held.yaml"
    held.write_text("cases: []")
    monkeypatch.setattr(pm, "HELD_OUT", held)
    monkeypatch.setattr(pm, "held_out_gate", lambda *a: __import__("agent_core.eval.part_freeze", fromlist=["x"]).held_out_gate(*a, held))  # fmt: skip
    monkeypatch.setattr(pm, "load_parts", lambda path: pytest.fail("opened"))
    args = ("run", "--set", "held_out", "--prompt", "1", "--model", "llama3.1:8b")
    assert go(fake, tmp_path / "evals", *args, "--runs", "1") == 2
    assert go(fake, tmp_path / "evals", *args, "--runs", "3") == 2
    assert "only after the freeze" in capsys.readouterr().out and not fake.sent


def test_the_freeze_command_does_not_open_the_held_out_requests(fake, tmp_path, monkeypatch, capsys):  # fmt: skip
    from pathlib import Path

    from agent_core.eval.part_freeze import HELD_OUT

    opened: list[Path] = []
    for name in ("read_text", "read_bytes"):
        real = getattr(Path, name)
        monkeypatch.setattr(Path, name, lambda self, *a, real=real, **k: opened.append(self) or real(self, *a, **k))  # fmt: skip
    assert go(fake, tmp_path / "evals", "freeze", "--prompt", "1", "--think", "off") == 0  # fmt: skip
    assert HELD_OUT not in opened and opened
    freeze = json.loads((tmp_path / "evals" / "freeze.json").read_text())
    assert len(freeze["items"]["git blob: agent_core/eval/suites/parts_held_out.yaml"]) == 40  # fmt: skip
    assert freeze["items"]["run_minutes of qwen3:14b"] == "120.0"
