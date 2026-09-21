"""FastAPI layer: S8 mobile hub assignment (`GET /runs/{id}/hubs`, docs/API.md)."""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from lumen_sim.api import routes_citizen
from lumen_sim.api.app import app
from lumen_sim.api.rate_limit import reset_rate_limits

client = TestClient(app)


@pytest.fixture(autouse=True)
def _reset_state():
    reset_rate_limits()
    routes_citizen.reset_citizen_store()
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


def _create_run(max_ticks: int = 4) -> str:
    r = client.post(
        "/runs", json={
            "scenario_id": "tallinn_coldsnap", "controller_name": "tallinn_line_rotation",
            "max_ticks": max_ticks,
        },
    )
    return r.json()["run_id"]


def test_get_run_hubs_unknown_run_is_404():
    assert client.get("/runs/does-not-exist/hubs").status_code == 404


def test_get_run_hubs_before_any_tick_computed_is_425(monkeypatch):
    # Create a run but don't wait for it -- there is a real (if narrow) window where a run exists
    # with zero computed ticks; simulate it directly against the run manager to avoid a flaky race.
    from lumen_sim.api.routes_runs import manager

    run_id = _create_run(max_ticks=1)
    run = manager.get(run_id)
    run.ticks = []  # force the "nothing computed yet" state deterministically
    r = client.get(f"/runs/{run_id}/hubs")
    assert r.status_code == 425


def test_get_run_hubs_returns_hub_list_with_expected_shape():
    run_id = _create_run(max_ticks=4)
    _wait_for_run(run_id)

    r = client.get(f"/runs/{run_id}/hubs")
    assert r.status_code == 200
    body = r.json()
    assert body["run_id"] == run_id
    assert body["tick"] == 3  # latest computed tick, 0-indexed
    assert body["hubs"], "the Tallinn twin has resilience hubs"
    for hub in body["hubs"]:
        assert hub["tier"] in ("T1", "T0D")
        assert isinstance(hub["powered"], bool)
        assert hub["chargers"] >= 0
        if not hub["v2g_capable"]:
            assert hub["assigned"] == []
            assert hub["chargers"] == 0
        assert hub["kw_committed"] == sum(a["kw_committed"] for a in hub["assigned"])


def test_get_run_hubs_explicit_tick_query_param():
    run_id = _create_run(max_ticks=4)
    _wait_for_run(run_id)

    r = client.get(f"/runs/{run_id}/hubs", params={"t": 1})
    assert r.status_code == 200
    assert r.json()["tick"] == 1


def test_get_run_hubs_tick_out_of_range_is_425():
    run_id = _create_run(max_ticks=2)
    _wait_for_run(run_id)
    r = client.get(f"/runs/{run_id}/hubs", params={"t": 999})
    assert r.status_code == 425


def test_get_run_hubs_negative_tick_is_404():
    run_id = _create_run(max_ticks=2)
    _wait_for_run(run_id)
    r = client.get(f"/runs/{run_id}/hubs", params={"t": -1})
    assert r.status_code == 404


def test_get_run_hubs_folds_in_volunteer_ev_checkins():
    run_id = _create_run(max_ticks=2)
    _wait_for_run(run_id)

    before = client.get(f"/runs/{run_id}/hubs").json()
    v2g_hubs = [h for h in before["hubs"] if h["v2g_capable"]]
    assert v2g_hubs, "expected at least one V2G-capable resilience hub in the Tallinn twin"
    target_hub = v2g_hubs[0]

    # A checked-in volunteer in the hub's own cell is distance 0 -- guaranteed nearest, so it must
    # be assigned (there is always at least one free charger slot on a fresh, otherwise-empty hub).
    checkin = client.post(
        "/citizen/checkins",
        json={"cell_id": target_hub["cell_id"], "kind": "volunteer_ev", "car_kwh": 55.0},
    ).json()

    after = client.get(f"/runs/{run_id}/hubs").json()
    hub_after = next(h for h in after["hubs"] if h["hub_id"] == target_hub["hub_id"])
    assigned_ids = {a["vehicle_id"] for a in hub_after["assigned"]}
    assert f"checkin-{checkin['checkin_id']}" in assigned_ids
