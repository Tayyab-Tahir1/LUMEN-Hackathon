"""FastAPI layer: TestClient coverage per docs/briefs/S4-lumen-api.md's test list."""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from lumen_sim.api.app import app
from lumen_sim.api.personas import PERSONAS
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


def test_health():
    assert client.get("/health").json() == {"status": "ok"}


def test_list_cities():
    r = client.get("/cities")
    assert r.status_code == 200
    # S8 pilot fix round 1 Phase B item 13: every committed city pack, not just Tallinn --
    # discovered from sim/data/*/city.json, so this asserts membership, not an exact list.
    ids = {c["id"] for c in r.json()}
    assert {"tallinn", "helsinki", "valencia"} <= ids
    assert {"id": "tallinn", "name": "Tallinn"} in r.json()


def test_get_city_geojson_shape():
    r = client.get("/cities/tallinn")
    assert r.status_code == 200
    body = r.json()
    assert body["id"] == "tallinn"
    assert len(body["districts"]) > 0
    assert len(body["cells"]) > 0
    assert len(body["sites"]) > 0


def test_get_unknown_city_is_404():
    assert client.get("/cities/nowhere").status_code == 404


def test_list_scenarios_includes_base_and_library_presets():
    r = client.get("/scenarios")
    assert r.status_code == 200
    ids = {s["id"] for s in r.json()}
    assert {"tallinn_coldsnap", "lviv_strike", "cyber_scada", "valencia_blackout"} <= ids


def test_scenario_titles_are_city_neutral():
    """S8 pilot fix round 1 Phase B closer #3: `title` never names a specific city, unlike
    `event_name`/`id` -- a Helsinki mentor picking a scenario shouldn't see "Tallinn cold snap" for
    a run about to execute entirely on the Helsinki pack."""
    by_id = {s["id"]: s for s in client.get("/scenarios").json()}
    for city_name in ("tallinn", "lviv", "valencia", "estonia"):
        for scenario in by_id.values():
            assert city_name not in scenario["title"].lower(), scenario


def test_weather_offline_snapshot():
    r = client.get("/weather/tallinn")
    assert r.status_code == 200
    assert len(r.json()["points"]) > 0


def test_grid_live_offline_snapshot():
    r = client.get("/grid/live")
    assert r.status_code == 200
    assert "frequency_hz" in r.json()


def test_create_alert():
    r = client.post(
        "/alerts", json={"segment": "t0d-cell-42", "text": "Cold snap incoming", "channel": "sms"}
    )
    assert r.status_code == 200
    body = r.json()
    assert body["segment"] == "t0d-cell-42"
    assert body["channel"] == "sms"


@pytest.mark.parametrize("persona_id", list(PERSONAS))
def test_consumer_persona_endpoints(persona_id):
    r = client.get(f"/consumers/{persona_id}")
    assert r.status_code == 200
    body = r.json()
    assert body["persona"] == persona_id
    assert len(body["consumption_kwh_by_hour"]) == 24
    assert len(body["price_eur_per_mwh_by_hour"]) == 24


def test_consumer_persona_unknown_is_404():
    assert client.get("/consumers/not-a-persona").status_code == 404


def test_run_lifecycle_create_poll_ticks_kpis():
    r = client.post("/runs", json={
        "scenario_id": "tallinn_coldsnap", "controller_name": "tallinn_line_rotation", "max_ticks": 6,
    })
    assert r.status_code == 200
    run_id = r.json()["run_id"]

    status = _wait_for_run(run_id)
    assert status["status"] == "completed", status.get("error")
    assert status["ticks_completed"] == 6
    kpis = status["kpis"]
    assert "survival_hours_by_tier" in kpis
    assert "strict_survival_hours_by_tier" in kpis  # addendum: API must return both
    assert "capacity_gap" in kpis
    assert "resilience_score_by_district" in kpis
    assert "people_hours_sheltered" in kpis
    assert "co2_avoided_kg" in kpis  # net figure
    assert "diesel_co2_kg" in kpis  # gross diesel-only figure, shown alongside the net one (M5)
    assert "diesel_burned_kwh" in kpis

    tick0 = client.get(f"/runs/{run_id}/ticks/0")
    assert tick0.status_code == 200
    assert tick0.json()["tick"] == 0
    assert "islands" in tick0.json()
    assert "planned_vs_applied" in tick0.json()

    # tick 999 is within a plausible horizon but not computed yet -- 425 Too Early, not 404
    # (docs/briefs/S4-fixes.md; see test_api_tick_powerflow_status.py for the full 425-vs-404 split)
    missing_tick = client.get(f"/runs/{run_id}/ticks/999")
    assert missing_tick.status_code == 425


def test_run_powerflow_endpoint():
    r = client.post("/runs", json={
        "scenario_id": "tallinn_coldsnap", "controller_name": "tallinn_line_rotation", "max_ticks": 2,
    })
    run_id = r.json()["run_id"]
    _wait_for_run(run_id)
    pf = client.get(f"/runs/{run_id}/powerflow/0")
    assert pf.status_code == 200
    body = pf.json()
    assert "converged" in body
    assert "bus_voltages_pu" in body


def test_run_lifecycle_with_lumen_milp_controller():
    r = client.post("/runs", json={
        "scenario_id": "tallinn_coldsnap", "controller_name": "lumen_milp", "max_ticks": 2,
    })
    assert r.status_code == 200
    status = _wait_for_run(r.json()["run_id"], timeout_s=120.0)
    assert status["status"] == "completed", status.get("error")


def test_create_run_unknown_scenario_is_400():
    r = client.post("/runs", json={"scenario_id": "nope", "controller_name": "tallinn_line_rotation"})
    assert r.status_code == 400


def test_create_run_unknown_controller_is_400():
    r = client.post("/runs", json={"scenario_id": "tallinn_coldsnap", "controller_name": "nope"})
    assert r.status_code == 400


def test_get_unknown_run_is_404():
    assert client.get("/runs/does-not-exist").status_code == 404


def test_action_decision_is_logged():
    r = client.post("/runs", json={
        "scenario_id": "tallinn_coldsnap", "controller_name": "tallinn_line_rotation", "max_ticks": 2,
    })
    run_id = r.json()["run_id"]
    decision = client.post(f"/runs/{run_id}/actions", json={
        "action_id": "precharge_ev_fleet", "decision": "approved", "tick": 0, "note": "ok",
    })
    assert decision.status_code == 200
    assert decision.json()["decision"] == "approved"


def test_cell_shed_and_restore_are_logged():
    r = client.post("/runs", json={
        "scenario_id": "tallinn_coldsnap", "controller_name": "tallinn_line_rotation", "max_ticks": 2,
    })
    run_id = r.json()["run_id"]
    city = client.get("/cities/tallinn").json()
    cell_id = city["cells"][0]["id"]

    shed = client.post(f"/runs/{run_id}/cells/{cell_id}/shed")
    assert shed.status_code == 200
    assert shed.json()["op"] == "shed"

    restore = client.post(f"/runs/{run_id}/cells/{cell_id}/restore")
    assert restore.status_code == 200
    assert restore.json()["op"] == "restore"

    bad = client.post(f"/runs/{run_id}/cells/not-a-cell/shed")
    assert bad.status_code == 404


def test_compare_lifecycle():
    r = client.post("/compare", json={"scenario_id": "lviv_strike", "max_ticks": 2})
    assert r.status_code == 200
    compare_id = r.json()["compare_id"]

    deadline = time.monotonic() + 120.0
    body = None
    while time.monotonic() < deadline:
        poll = client.get(f"/compare/{compare_id}")
        assert poll.status_code == 200
        body = poll.json()
        if body["status"] in ("completed", "failed"):
            break
        time.sleep(0.2)
    assert body is not None and body["status"] == "completed", body
    assert set(body["results"]) == {
        "tallinn_line_rotation", "valencia_gensets_only", "lviv_groups_diesel", "lumen_milp",
    }


def test_websocket_delivers_ticks_and_honours_pause_seek():
    r = client.post("/runs", json={
        "scenario_id": "tallinn_coldsnap", "controller_name": "tallinn_line_rotation", "max_ticks": 5,
    })
    run_id = r.json()["run_id"]
    _wait_for_run(run_id)

    with client.websocket_connect(f"/runs/{run_id}/stream") as ws:
        ws.send_json({"action": "pause"})
        ws.send_json({"action": "seek", "tick": 3})
        ws.send_json({"action": "speed", "value": 100.0})
        ws.send_json({"action": "play"})
        first = ws.receive_json()
        assert first["tick"] == 3
        second = ws.receive_json()
        assert second["tick"] == 4
        end = ws.receive_json()
        assert end == {"event": "end", "status": "completed"}


def test_rate_limit_returns_429_after_burst():
    for _ in range(25):
        client.post("/alerts", json={"segment": "x", "text": "y"})
    r = client.post("/alerts", json={"segment": "x", "text": "y"})
    assert r.status_code == 429
