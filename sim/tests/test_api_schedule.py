"""FastAPI layer: S8 rotation timetable (`GET /runs/{id}/schedule`, `GET /cells/{id}/group`)."""

from __future__ import annotations

import time

from fastapi.testclient import TestClient

from lumen_sim.api.app import app

client = TestClient(app)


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


def _a_cell() -> dict:
    city = client.get("/cities/tallinn").json()
    return city["cells"][0]


def test_get_cell_group_known_cell():
    cell = _a_cell()
    r = client.get(f"/cells/{cell['id']}/group")
    assert r.status_code == 200
    body = r.json()
    assert body == {"cell_id": cell["id"], "group_id": cell["group_id"], "district_id": cell["district_id"]}


def test_get_cell_group_unknown_cell_is_404():
    assert client.get("/cells/not-a-cell/group").status_code == 404


def test_get_run_schedule_unknown_run_is_404():
    r = client.get("/runs/does-not-exist/schedule", params={"group": "1.1"})
    assert r.status_code == 404


def test_get_run_schedule_unknown_group_is_404():
    run_id = client.post(
        "/runs", json={"scenario_id": "lviv_strike", "controller_name": "lviv_groups_diesel", "max_ticks": 2},
    ).json()["run_id"]
    _wait_for_run(run_id)
    r = client.get(f"/runs/{run_id}/schedule", params={"group": "no-such-group"})
    assert r.status_code == 404


def test_get_run_schedule_returns_blocks_covering_computed_ticks():
    cell = _a_cell()
    run_id = client.post(
        "/runs", json={"scenario_id": "lviv_strike", "controller_name": "lviv_groups_diesel", "max_ticks": 4},
    ).json()["run_id"]
    status = _wait_for_run(run_id)
    assert status["status"] == "completed"

    r = client.get(f"/runs/{run_id}/schedule", params={"group": cell["group_id"]})
    assert r.status_code == 200
    body = r.json()
    assert body["run_id"] == run_id
    assert body["group_id"] == cell["group_id"]
    assert cell["id"] in body["cell_ids"]
    assert body["ticks_completed"] == 4
    assert body["blocks"], "at least one block over 4 computed ticks"
    total_ticks = sum(b["end_tick"] - b["start_tick"] + 1 for b in body["blocks"])
    assert total_ticks == 4
    for block in body["blocks"]:
        assert block["state"] in ("on", "reduced", "off")


def test_get_run_schedule_for_lumen_milp_is_not_always_on():
    # Regression (Opus review HIGH #6): lumen_milp never populates `forced_off_cell_ids`, which
    # used to make every lumen_milp schedule read "on" for the whole run regardless of real
    # shedding. `aging_cable` has a real single-district outage within its first hours.
    run_id = client.post(
        "/runs", json={"scenario_id": "aging_cable", "controller_name": "lumen_milp", "max_ticks": 20},
    ).json()["run_id"]
    status = _wait_for_run(run_id, timeout_s=120.0)
    assert status["status"] == "completed"

    city = client.get("/cities/tallinn").json()
    states_seen: set[str] = set()
    for cell in city["cells"]:
        r = client.get(f"/runs/{run_id}/schedule", params={"group": cell["group_id"]})
        if r.status_code != 200:
            continue
        states_seen.update(b["state"] for b in r.json()["blocks"])
    assert states_seen - {"on"}, "expected at least one non-'on' block somewhere across all groups"


def test_get_run_schedule_for_lviv_tier_exempt_reports_reduced_not_off():
    # Regression (Opus review HIGH #6): `lviv_groups_diesel` sets `tier_exempt=True` -- a group
    # whose essential tiers stay served while comfort tiers are cut must show "reduced", never a
    # controller-self-report-derived "off" that would tell a resident they have no power at all
    # when they still do for anything essential.
    run_id = client.post(
        "/runs", json={"scenario_id": "lviv_strike", "controller_name": "lviv_groups_diesel", "max_ticks": 8},
    ).json()["run_id"]
    status = _wait_for_run(run_id)
    assert status["status"] == "completed"

    city = client.get("/cities/tallinn").json()
    states_seen: set[str] = set()
    for cell in city["cells"]:
        r = client.get(f"/runs/{run_id}/schedule", params={"group": cell["group_id"]})
        if r.status_code != 200:
            continue
        states_seen.update(b["state"] for b in r.json()["blocks"])
    assert states_seen <= {"on", "reduced", "off"}
    assert "reduced" in states_seen, (
        "expected at least one 'reduced' block under tier_exempt (a group with essential tiers "
        "served but comfort tiers cut must never collapse into 'on' or 'off' alone)"
    )


def test_get_run_schedule_requires_group_query_param():
    run_id = client.post(
        "/runs", json={"scenario_id": "lviv_strike", "controller_name": "lviv_groups_diesel", "max_ticks": 1},
    ).json()["run_id"]
    r = client.get(f"/runs/{run_id}/schedule")
    assert r.status_code == 422
