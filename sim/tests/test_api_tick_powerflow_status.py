"""Negative test (docs/briefs/S4-fixes.md): GET /runs/{id}/ticks/{tick} and
GET /runs/{id}/powerflow/{tick} must return 425 Too Early for a tick within the run's horizon that
hasn't been computed yet, and 404 only for a tick that can never be valid (negative) or an unknown
run -- never an unhandled 500 either way."""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from lumen_sim.api.app import app
from lumen_sim.api.rate_limit import reset_rate_limits

client = TestClient(app)


@pytest.fixture(autouse=True)
def _reset_rate_limits():
    reset_rate_limits()
    yield


def _wait_for_run(run_id: str, timeout_s: float = 60.0) -> dict:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        r = client.get(f"/runs/{run_id}")
        assert r.status_code == 200
        body = r.json()
        if body["status"] in ("completed", "failed"):
            return body
        time.sleep(0.1)
    raise TimeoutError(f"run {run_id} did not finish within {timeout_s}s")


def _create_run(max_ticks: int = 2) -> str:
    r = client.post("/runs", json={
        "scenario_id": "tallinn_coldsnap", "controller_name": "tallinn_line_rotation",
        "max_ticks": max_ticks,
    })
    assert r.status_code == 200
    return r.json()["run_id"]


@pytest.mark.parametrize("path_template", ["/runs/{run_id}/ticks/{tick}", "/runs/{run_id}/powerflow/{tick}"])
class TestTickBoundsStatusSplit:
    def test_not_yet_computed_tick_is_425(self, path_template):
        run_id = _create_run(max_ticks=2)
        status = _wait_for_run(run_id)
        assert status["status"] == "completed", status.get("error")
        r = client.get(path_template.format(run_id=run_id, tick=999))
        assert r.status_code == 425
        assert r.status_code != 500

    def test_negative_tick_is_404(self, path_template):
        run_id = _create_run(max_ticks=2)
        _wait_for_run(run_id)
        r = client.get(path_template.format(run_id=run_id, tick=-1))
        assert r.status_code == 404
        assert r.status_code != 500

    def test_unknown_run_is_404(self, path_template):
        r = client.get(path_template.format(run_id="does-not-exist", tick=0))
        assert r.status_code == 404
        assert r.status_code != 500

    def test_valid_computed_tick_is_200(self, path_template):
        run_id = _create_run(max_ticks=2)
        _wait_for_run(run_id)
        r = client.get(path_template.format(run_id=run_id, tick=0))
        assert r.status_code == 200
