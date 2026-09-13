"""M1(c): DELETE /runs/{run_id}."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from lumen_sim.api.app import app
from lumen_sim.api.rate_limit import reset_rate_limits

client = TestClient(app)


@pytest.fixture(autouse=True)
def _reset_rate_limits():
    reset_rate_limits()
    yield


def test_delete_run_returns_204(_wait=None):
    r = client.post("/runs", json={
        "scenario_id": "tallinn_coldsnap", "controller_name": "tallinn_line_rotation", "max_ticks": 1,
    })
    run_id = r.json()["run_id"]

    delete = client.delete(f"/runs/{run_id}")
    assert delete.status_code == 204

    assert client.get(f"/runs/{run_id}").status_code == 404


def test_delete_unknown_run_is_404():
    assert client.delete("/runs/does-not-exist").status_code == 404
