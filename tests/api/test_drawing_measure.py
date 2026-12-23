"""D-053 as accepted: measuring a part in a request is limited in number and in time."""

from __future__ import annotations

import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from drawing_support import Shop
from jobs_support import SLEEPER, pid_alive

from cad_adapters.mock import MockAdapter
from cad_engine.executor.process import SubprocessLauncher
from common.errors import ErrorCode
from common.results import ResultEnvelope


class Gate:
    """Adapters whose ``inspect_shape`` waits until ``open`` is set; ``peak`` is how many waited together."""

    def __init__(self) -> None:
        self.open, self.lock = threading.Event(), threading.Lock()
        self.now = self.peak = self.calls = 0

    def adapter(self) -> MockAdapter:
        gate = self

        class Slow(MockAdapter):
            def execute_operation(self, operation):
                if operation.operation == "inspect_shape":
                    with gate.lock:
                        gate.now += 1
                        gate.calls += 1
                        gate.peak = max(gate.peak, gate.now)
                    assert gate.open.wait(20)
                    with gate.lock:
                        gate.now -= 1
                return super().execute_operation(operation)

        return Slow(export_formats=["FCStd"], writes_files=True)

    def wait_for(self, calls: int) -> None:
        deadline = time.monotonic() + 10
        while self.calls < calls:
            assert time.monotonic() < deadline
            time.sleep(0.01)


@pytest.fixture
def gated(tmp_path):
    gate = Gate()
    shop = Shop(tmp_path, gate.adapter, measure_wait_seconds=0.2)
    real = shop.make

    def make():
        adapter = real()
        for name in ("p1", "p2", "p3"):
            adapter.inspections[name] = shop.part
        return adapter

    shop.make = make
    for k, name in enumerate(("p1", "p2", "p3")):
        shop.upload(name, b"x" * (k + 1))
    yield shop, gate
    gate.open.set()
    shop.api.runtime.close()


def test_a_third_measurement_at_the_same_time_is_refused_and_can_be_repeated(gated) -> None:  # fmt: skip
    shop, gate = gated

    def options(name: str):
        return shop.client.get(f"{shop.documents}/{name}/drawing-options")

    with ThreadPoolExecutor(3) as pool:
        running = [pool.submit(options, name) for name in ("p1", "p2")]
        gate.wait_for(2)
        refused = options("p3")
        assert refused.status_code == 429, refused.text
        error = refused.json()["error"]
        assert (error["code"], error["retryable"]) == ("RATE_LIMITED", True)
        assert "Other parts are being measured" in error["message"]
        gate.open.set()
        assert [f.result(20).status_code for f in running] == [200, 200]
    assert gate.peak == 2 and gate.calls == 2
    assert options("p3").status_code == 200  # the slots are free again
    assert shop.leftovers() == []


def test_a_part_asked_for_twice_at_once_is_measured_once(gated) -> None:
    shop, gate = gated
    shop.api.runtime.measure_slots = threading.BoundedSemaphore(1)
    shop.api.runtime.measure_wait_seconds = 20
    url = f"{shop.documents}/p1/drawing-options"
    with ThreadPoolExecutor(2) as pool:
        both = [pool.submit(shop.client.get, url) for _ in range(2)]
        gate.wait_for(1)
        gate.open.set()
        assert [f.result(20).status_code for f in both] == [200, 200]
    assert gate.calls == 1


def test_a_measurement_that_takes_too_long_is_killed_and_says_so(tmp_path) -> None:
    pid_file = tmp_path / "child.pid"

    class Hangs(MockAdapter):
        def execute_operation(self, operation):
            if operation.operation != "inspect_shape" or pid_file.exists():
                return super().execute_operation(operation)
            SubprocessLauncher().launch(
                [sys.executable, "-c", SLEEPER, str(pid_file)],
                env=dict(os.environ),
                cwd=tmp_path,
                timeout_seconds=60,
            )
            return ResultEnvelope.fail(ErrorCode.EXECUTION_FAILED, "Stopped.")

    shop = Shop(
        tmp_path,
        lambda: Hangs(export_formats=["FCStd"], writes_files=True),
        measure_timeout_seconds=2.0,
    )
    try:
        url = f"{shop.documents}/plate/drawing-options"
        began = time.monotonic()
        out = shop.client.get(url)
        assert time.monotonic() - began < 15
        assert out.status_code == 504, out.text
        error = out.json()["error"]
        assert (error["code"], error["retryable"]) == ("EXECUTION_TIMEOUT", True)
        assert "longer than 2 seconds" in error["message"]
        assert not pid_alive(int(pid_file.read_text()))
        assert shop.leftovers() == []
        assert shop.client.get(url).status_code == 200  # not remembered as a failure
    finally:
        shop.api.runtime.close()
