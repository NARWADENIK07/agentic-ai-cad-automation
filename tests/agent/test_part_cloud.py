"""F39: the cloud runner with a fake provider. Nothing here can reach the network, and no real key is read.

The real adapter writes each message, and a made-up transport takes it. So what is compared is what would be sent.
"""

from __future__ import annotations

import copy
import json
import socket
from pathlib import Path

import httpx
import pytest
import yaml
from drafting_support import plus, v
from test_practice_drafts import CASES, QUOTES, _draft

from agent_core.drafting import PartDraft
from agent_core.drafting.ask_model import instructions
from agent_core.eval import part_cloud as pc
from agent_core.eval.part_freeze import HELD_OUT as REAL_HELD_OUT
from agent_core.eval.part_freeze import HELD_OUT_ITEM, git_blob
from agent_core.eval.part_runner import read_lines
from agent_core.eval.part_spending import Spending
from agent_core.prompts import wrap_request
from common.config import PROJECT_ROOT
from common.errors import CADError
from llm_gateway.config import load_providers_config
from llm_gateway.schema import strict_schema

HAIKU, SONNET = "claude-haiku-5-5", "claude-sonnet-5-6"
KEY = "made-up-key-for-tests"
BY_REQUEST = {c.request: _draft(n, c) for n, c in CASES.items() if n in QUOTES}
REQUESTS = [c.request for c in CASES.values()]


@pytest.fixture(autouse=True)
def network(monkeypatch):
    """Every way out is closed. Each try is noted, and no test may leave one."""
    tried: list[str] = []

    def closed(name):
        def stop(*args, **kwargs):
            tried.append(name)
            raise AssertionError(f"a test tried the network: {name}")

        return stop

    for name in ("connect", "connect_ex", "sendto"):
        monkeypatch.setattr(socket.socket, name, closed(name))
    for name in ("create_connection", "getaddrinfo"):
        monkeypatch.setattr(socket, name, closed(name))
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", closed("http"))
    yield tried
    assert tried == []


class Cloud:
    """Stands in for the provider. ``faults``: number of the call: what happens instead of an answer."""

    def __init__(self) -> None:
        self.bodies: list[dict] = []
        self.headers: list[httpx.Headers] = []
        self.faults: dict[int, object] = {}
        self.usage = {"input_tokens": 4000, "output_tokens": 1000}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.bodies.append(json.loads(request.content))
        self.headers.append(request.headers)
        fault = self.faults.get(len(self.bodies))
        if isinstance(fault, BaseException):
            raise fault
        if isinstance(fault, httpx.Response):
            return fault
        text = self.bodies[-1]["messages"][-1]["content"]
        text = text[0]["text"].split("\n")[1]
        answer = BY_REQUEST.get(text) or {"features": [], "values": [], "choices": [], "not_expressible": [text]}  # fmt: skip
        return self.answer(json.dumps(answer))

    def answer(self, text: str, stop: str = "end_turn") -> httpx.Response:
        return httpx.Response(200, json={"model": self.bodies[-1]["model"], "stop_reason": stop, "usage": self.usage, "content": [{"type": "text", "text": text}]})  # fmt: skip


@pytest.fixture
def cloud(tmp_path, monkeypatch):
    """A made-up file stands in for the held-out requests: the first 15 complete practice requests."""
    held = tmp_path / "held.yaml"
    held.write_text((PROJECT_ROOT / "agent_core/eval/suites/parts_practice.yaml").read_text())  # fmt: skip
    monkeypatch.setattr(pc, "HELD_OUT", held)
    monkeypatch.setattr(pc, "committed_blob", lambda path: git_blob(path.read_bytes()))
    return Cloud()


def go(cloud: Cloud, root: Path, *args: str) -> int:
    return pc.main(list(args), root=root, environ={"ANTHROPIC_API_KEY": KEY}, transport=httpx.MockTransport(cloud))  # fmt: skip


def run(cloud, root, set_="practice", model=HAIKU, *more, allow=True) -> int:
    flag = ("--allow-external",) if allow else ()
    return go(cloud, root, "run", "--set", set_, "--model", model, *flag, *more)


@pytest.fixture
def root(tmp_path, cloud):
    root = tmp_path / "evals"
    assert go(cloud, root, "freeze") == 0
    return root


# ---- no network ---------------------------------------------------------------------------------------------
def test_the_guard_of_these_tests_catches_every_way_out(network):
    for way in (
        lambda: httpx.get("https://example.com"),
        lambda: socket.create_connection(("example.com", 443)),
        lambda: socket.getaddrinfo("example.com", 443),
        lambda: socket.socket().connect(("127.0.0.1", 9)),
    ):
        with pytest.raises(AssertionError, match="tried the network"):
            way()
    assert len(network) == 4
    network.clear()


def test_a_whole_measurement_makes_no_network_call(cloud, root, network):
    assert run(cloud, root) == 0 and run(cloud, root, "held_out") == 0
    assert len(cloud.bodies) == 30 + 90 and network == []


# ---- what is sent, word for word ------------------------------------------------------------------------------
def only_these_were_sent(bodies: list[dict], requests: list[str], model: str = HAIKU) -> None:  # fmt: skip
    """Every byte of every message is known: our prompt, our answer format, one request text."""
    entry = load_providers_config().providers[pc.MODELS[model]]
    expected = [
        {
            "model": model,
            "max_tokens": entry.max_output_tokens,
            "messages": [{"role": "user", "content": [{"type": "text", "text": wrap_request(r)}]}],
            "system": instructions(pc.PROMPT_VERSION)[1],
            "output_config": {
                "effort": entry.effort,
                "format": {"type": "json_schema", "schema": strict_schema(PartDraft.model_json_schema())},
            },
        }
        for r in requests
    ]  # fmt: skip
    assert bodies == expected


def test_every_outgoing_message_word_for_word(cloud, root):
    assert run(cloud, root) == 0
    only_these_were_sent(cloud.bodies, REQUESTS)
    assert run(cloud, root, "held_out") == 0
    only_these_were_sent(cloud.bodies[30:], REQUESTS * 3)
    for headers in cloud.headers:
        assert set(headers) <= {"host", "accept", "accept-encoding", "connection", "user-agent", "content-length", "content-type", "x-api-key", "anthropic-version"}  # fmt: skip
        assert headers["user-agent"].startswith("python-httpx/")


def test_our_prompt_holds_nothing_of_a_request_a_path_or_a_person():
    text = instructions(pc.PROMPT_VERSION)[1]
    for private in (*REQUESTS, str(Path.home()), Path.home().name, str(PROJECT_ROOT), "practice_", "held_"):  # fmt: skip
        assert private not in text


@pytest.mark.parametrize("leak", ["system", "user", "earlier", "field", "case_id"])
def test_a_deliberate_leak_is_caught(leak, cloud, root, monkeypatch):
    """The comparison is worth something only when it fails for each of these."""
    from llm_gateway import Message
    from llm_gateway.providers.anthropic import AnthropicProvider

    real = AnthropicProvider._post

    def leaking(self, path, body, headers, timeout_seconds):
        body = copy.deepcopy(body)
        if leak == "system":
            body["system"] += f"\nProject folder: {PROJECT_ROOT}"
        elif leak == "user":
            body["messages"][0]["content"][0]["text"] += "\nExpected volume: 4712 mm3"
        elif leak == "earlier":
            body["messages"].insert(0, {"role": "assistant", "content": [{"type": "text", "text": "an earlier answer"}]})  # fmt: skip
        elif leak == "field":
            body["metadata"] = {"user_id": "someone"}
        return real(self, path, body, headers, timeout_seconds)

    if leak == "case_id":
        from agent_core.drafting import ask_model

        monkeypatch.setattr(ask_model, "messages", lambda r, version=None: [Message(role="system", content=instructions(version)[1]), Message(role="user", content=wrap_request(r) + " practice_spacer_long")])  # fmt: skip
    else:
        monkeypatch.setattr(AnthropicProvider, "_post", leaking)
    run(cloud, root)
    assert cloud.bodies
    with pytest.raises(AssertionError):
        only_these_were_sent(cloud.bodies, REQUESTS[: len(cloud.bodies)])


# ---- allowed for one command only -------------------------------------------------------------------------------
def test_without_the_permission_nothing_is_sent_or_opened(cloud, root, monkeypatch, capsys):  # fmt: skip
    monkeypatch.setattr(pc, "load_parts", lambda path: pytest.fail("opened"))
    assert run(cloud, root, allow=False) == 2
    assert run(cloud, root, "held_out", allow=False) == 2
    assert "--allow-external" in capsys.readouterr().out
    assert not cloud.bodies and Spending(root).total() == 0


def test_the_permission_is_not_kept(cloud, root, capsys):
    cloud.faults[3] = httpx.ConnectError("gone")
    assert run(cloud, root) == 3
    (folder,) = root.glob("*-practice")
    assert go(cloud, root, "resume", str(folder)) == 2
    assert len(cloud.bodies) == 3
    assert go(cloud, root, "resume", str(folder), "--allow-external") == 0


def test_the_configuration_of_the_app_stays_closed_and_local():
    config = load_providers_config()
    assert config.privacy.allow_external_data_transfer is False
    assert config.default_provider == "ollama"


def test_the_gateway_itself_refuses_without_the_permission(cloud, root, tmp_path):
    """A second lock: also when the command line were wrong."""
    from agent_core.eval.part_runner import Refused, run_set

    provider = pc.provider_for(HAIKU, environ={"ANTHROPIC_API_KEY": KEY}, transport=httpx.MockTransport(cloud))  # fmt: skip
    cases = list(CASES.values())[:1]
    with pytest.raises(Refused, match="local"):
        run_set(cases, provider, pc.settings_of(HAIKU, "practice"), tmp_path / "x", runs=1)  # fmt: skip
    with pytest.raises(Refused, match="not called"):
        run_set(cases, provider, pc.settings_of(HAIKU, "practice"), tmp_path / "x", runs=1, ask=pc.first_try(False), external=True)  # fmt: skip
    assert not cloud.bodies


# ---- one try, no second one -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("bad", ["no json", "fault in the draft", "schema"])
def test_no_second_try_is_sent(bad, cloud, root):
    name = "spacer_long"
    text = "no json" if bad == "no json" else json.dumps(plus(_draft(name, CASES[name]), v("disc.width", 25, "25 mm long")))  # fmt: skip
    first = list(CASES).index(name) + 1
    stop = "schema_enforcement_failed" if bad == "schema" else "end_turn"
    cloud.faults[first] = httpx.Response(200, json={"model": HAIKU, "stop_reason": stop, "usage": cloud.usage, "content": [{"type": "text", "text": text}]})  # fmt: skip
    assert run(cloud, root) == 0
    only_these_were_sent(cloud.bodies, REQUESTS)
    (folder,) = root.glob("*-practice")
    line = read_lines(folder)[first - 1]
    assert not line.first.valid and line.correction is None and len(line.calls) == 1


def test_a_timeout_is_a_failure_and_is_not_sent_again(cloud, root):
    cloud.faults[1] = httpx.ReadTimeout("late")
    assert run(cloud, root) == 0
    (folder,) = root.glob("*-practice")
    assert read_lines(folder)[0].first.state == "timeout" and len(cloud.bodies) == 30
    assert sum(not e.settled for e in Spending(root).entries()) == 1


def test_an_answer_that_was_cut_is_a_failure(cloud, root):
    cloud.faults[1] = httpx.Response(200, json={"model": HAIKU, "stop_reason": "max_tokens", "usage": cloud.usage, "content": []})  # fmt: skip
    assert run(cloud, root) == 0
    (folder,) = root.glob("*-practice")
    assert read_lines(folder)[0].first.state == "cut"


@pytest.mark.parametrize(("status", "code"), [(429, 3), (529, 3), (500, 3), (401, 2), (400, 2)])  # fmt: skip
def test_a_provider_that_does_not_serve_stops_the_run_without_a_retry(status, code, cloud, root, capsys):  # fmt: skip
    cloud.faults[2] = httpx.Response(status, json={"error": {"type": "some_error", "message": "secret words"}})  # fmt: skip
    assert run(cloud, root) == code
    assert len(cloud.bodies) == 2
    shown = capsys.readouterr().out
    assert "INCOMPLETE" in shown and "secret words" not in shown and KEY not in shown


# ---- the hard stop ----------------------------------------------------------------------------------------------------
def leave(root: Path, microusd: int) -> None:
    """An earlier run has used up all but ``microusd`` of the 15 dollars."""
    spending = Spending(root)
    spending.reserve(15_000_000 - microusd - spending.total(), SONNET, "earlier", 1)


def test_a_run_that_reaches_the_limit_is_incomplete(cloud, root, capsys):
    leave(root, 30_000)
    assert run(cloud, root) == 4
    sent = len(cloud.bodies)
    shown = capsys.readouterr().out
    assert 0 < sent < 30 and 14_990_000 < Spending(root).total() <= 15_000_000
    assert "INCOMPLETE" in shown and "of $15.00" in shown
    (folder,) = root.glob("*-practice")
    assert go(cloud, root, "resume", str(folder), "--allow-external") == 4
    assert len(cloud.bodies) == sent
    assert "INCOMPLETE" in (folder / "report.md").read_text()


def test_a_held_out_run_that_reaches_the_limit_does_not_count(cloud, root, capsys):  # fmt: skip
    assert run(cloud, root) == 0
    leave(root, 50_000)
    capsys.readouterr()
    assert run(cloud, root, "held_out") == 4
    shown = capsys.readouterr().out
    assert "INCOMPLETE" in shown and "does not count as reaching the target" in shown


# ---- order, freeze and sittings ------------------------------------------------------------------------------------------
def test_nothing_runs_without_a_freeze(cloud, tmp_path, capsys):
    assert run(cloud, tmp_path / "evals") == 2
    assert "freeze" in capsys.readouterr().out and not cloud.bodies


def test_the_connection_check_comes_before_the_held_out_requests(cloud, root, capsys):
    assert run(cloud, root, "held_out") == 2
    assert "practice" in capsys.readouterr().out and not cloud.bodies


def test_sonnet_waits_for_the_sitting_of_haiku(cloud, root, capsys):
    assert run(cloud, root, model=SONNET) == 2
    assert run(cloud, root) == 0
    assert run(cloud, root, model=SONNET) == 2
    assert HAIKU in capsys.readouterr().out
    assert run(cloud, root, "held_out") == 0
    assert run(cloud, root, model=SONNET) == 0
    only_these_were_sent(cloud.bodies[-30:], REQUESTS, SONNET)


def test_one_practice_run_and_one_sitting(cloud, root, capsys):
    assert run(cloud, root) == 0 and run(cloud, root) == 2
    assert run(cloud, root, "held_out") == 0 and run(cloud, root, "held_out") == 2
    assert len(cloud.bodies) == 120


@pytest.mark.parametrize("what", ["price", "effort", "code", "limit"])
def test_a_change_after_the_freeze_stops_the_run(what, cloud, root, monkeypatch, capsys):  # fmt: skip
    if what == "code":
        monkeypatch.setattr(pc, "FILES", (*pc.FILES[:-1], "agent_core/eval/metrics.py"))
    elif what == "limit":
        monkeypatch.setattr(pc, "LIMIT_MICROUSD", 99_000_000)
    else:
        config = load_providers_config()
        entry = config.providers[pc.MODELS[HAIKU]]
        new = {"effort": "high"} if what == "effort" else {"price": entry.price.model_copy(update={"input_usd_per_mtok": 9.0})}  # fmt: skip
        config.providers[pc.MODELS[HAIKU]] = entry.model_copy(update=new)
        monkeypatch.setattr(pc, "load_providers_config", lambda: config)
    assert run(cloud, root) == 2
    assert "differs from the freeze" in capsys.readouterr().out and not cloud.bodies


def test_the_freeze_command_opens_no_request_needs_no_key_and_sends_nothing(cloud, tmp_path, monkeypatch):  # fmt: skip
    opened: list[Path] = []
    for name in ("read_text", "read_bytes"):
        real = getattr(Path, name)
        monkeypatch.setattr(Path, name, lambda self, *a, real=real, **k: opened.append(self) or real(self, *a, **k))  # fmt: skip
    monkeypatch.setattr(pc, "committed_blob", lambda path: "0" * 40)
    root = tmp_path / "new"
    assert pc.main(["freeze"], root=root, environ={}, transport=httpx.MockTransport(cloud)) == 0  # fmt: skip
    assert opened and pc.HELD_OUT not in opened and REAL_HELD_OUT not in opened
    items = json.loads((root / "freeze.json").read_text())["items"]
    assert not cloud.bodies and HELD_OUT_ITEM in items
    for name in ("agent_core/drafting/owner.py", "agent_core/eval/part_cloud.py", "agent_core/eval/part_spending.py", "llm_gateway/providers/anthropic.py", "answer format", f"provider entry of {HAIKU}", f"provider entry of {SONNET}"):  # fmt: skip
        assert name in items, name
    assert items[f"seed of {HAIKU}"] == items[f"temperature of {HAIKU}"] == "not sent"


def test_the_freeze_covers_every_file_it_names():
    for name in pc.FILES:
        assert (PROJECT_ROOT / name).is_file(), name


# ---- the report -----------------------------------------------------------------------------------------------------------
def test_the_report_of_a_sitting(cloud, root, capsys):
    assert run(cloud, root) == 0
    assert "Second look" not in capsys.readouterr().out
    cloud.faults[31] = httpx.ReadTimeout("late")
    assert run(cloud, root, "held_out") == 0
    shown = capsys.readouterr().out
    assert shown.count("# Second look at seen requests") == 1
    assert "INCOMPLETE" not in shown and "After one correction" not in shown
    spent = Spending(root)
    by_run = [sum(e.microusd for e in spent.entries() if e.run == r and e.folder.endswith("held_out")) for r in (1, 2, 3)]  # fmt: skip
    assert by_run[0] > by_run[1] == by_run[2] == 30 * 900  # $0.10 and $0.50 per million
    row = next(x for x in shown.splitlines() if x.startswith("| Real cost"))
    assert row == f"| Real cost, in US dollars | {' | '.join(f'{c / 1e6:.4f}' for c in by_run)} |"  # fmt: skip
    assert "| Calls without an answer, counted in full | 1 | 0 | 0 |" in shown
    assert f"${spent.total() / 1e6:.4f} of $15.00" in shown
    assert "It releases nothing" in shown and "no second try" in shown
    (folder,) = root.glob("*held_out")
    assert (folder / "report.md").read_text().strip() in shown
    assert go(cloud, root, "report", str(folder)) == 0


def test_of_the_held_out_requests_only_counts_are_shown(cloud, root, capsys):
    assert run(cloud, root) == 0
    capsys.readouterr()
    cloud.faults[31] = httpx.Response(200, json={"model": HAIKU, "stop_reason": "end_turn", "usage": cloud.usage, "content": [{"type": "text", "text": "Zebra"}]})  # fmt: skip
    assert run(cloud, root, "held_out") == 0
    shown = capsys.readouterr().out
    cases = yaml.safe_load(pc.HELD_OUT.read_text())["cases"]
    assert "Zebra" not in shown
    assert all(c["id"] not in shown and c["request"] not in shown for c in cases)


def test_the_key_is_in_one_header_only_and_nowhere_on_disk(cloud, root, capsys):
    assert run(cloud, root) == 0
    assert all(h["x-api-key"] == KEY for h in cloud.headers)
    assert KEY not in json.dumps(cloud.bodies) + capsys.readouterr().out
    assert all(KEY not in p.read_text() for p in root.rglob("*") if p.is_file())


def test_without_a_key_nothing_starts(cloud, root, capsys):
    args = ["run", "--set", "practice", "--model", HAIKU, "--allow-external"]
    assert pc.main(args, root=root, environ={}, transport=httpx.MockTransport(cloud)) == 2  # fmt: skip
    assert not cloud.bodies and not list(root.glob("*-practice"))


def test_only_the_two_named_models(cloud, root):
    with pytest.raises(SystemExit):
        run(cloud, root, model="gpt-4.1")
    with pytest.raises((KeyError, CADError)):
        pc.provider_for("gpt-4.1", environ={})


def test_only_a_folder_of_the_cloud_runs_goes_on(cloud, root, tmp_path, capsys):
    other = tmp_path / "other"
    other.mkdir()
    (other / "run.json").write_text('{"model": "claude-haiku-5-5", "set": "practice", "runs": 1}')  # fmt: skip
    assert go(cloud, root, "resume", str(other), "--allow-external") == 2
    assert go(cloud, root, "resume", str(root / "nothing"), "--allow-external") == 2
    assert "not a folder of a cloud run" in capsys.readouterr().out and not cloud.bodies
