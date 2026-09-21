"""API integration for S8 pilot fix round 1 Phase B item 13: `city_id` threaded through the run
lifecycle and the per-city weather/grid-live endpoints. All against the real committed Helsinki/
Valencia packs -- no fixtures, no mocking of the engine."""

from __future__ import annotations

import time

from fastapi.testclient import TestClient

from lumen_sim.api.app import app
from lumen_sim.api.rate_limit import reset_rate_limits

client = TestClient(app)


def setup_function() -> None:
    reset_rate_limits()


def _wait_for_run(run_id: str, timeout_s: float = 90.0) -> dict:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        body = client.get(f"/runs/{run_id}").json()
        if body["status"] in ("completed", "failed"):
            return body
        time.sleep(0.1)
    raise TimeoutError(f"run {run_id} did not finish within {timeout_s}s")


def test_list_cities_includes_every_committed_pack():
    ids = {c["id"] for c in client.get("/cities").json()}
    assert {"tallinn", "helsinki", "valencia"} <= ids


def test_weather_endpoint_is_city_specific_not_always_tallinn():
    tallinn_points = client.get("/weather/tallinn").json()["points"]
    helsinki_points = client.get("/weather/helsinki").json()["points"]
    # Different grids over different bboxes -- the pre-fix bug served the identical Tallinn
    # snapshot (by lat/lon) for every city regardless of which one was requested.
    tallinn_latlon = {(p["lat"], p["lon"]) for p in tallinn_points}
    helsinki_latlon = {(p["lat"], p["lon"]) for p in helsinki_points}
    assert tallinn_latlon.isdisjoint(helsinki_latlon)


def test_weather_unknown_city_is_404():
    assert client.get("/weather/nowhereville").status_code == 404


def test_grid_live_for_tallinn_returns_a_real_snapshot():
    body = client.get("/cities/tallinn/grid-live").json()
    assert body["city_id"] == "tallinn"
    assert body["grid_live"] is not None
    assert body["note"] is None


def test_grid_live_for_helsinki_is_null_with_a_note():
    body = client.get("/cities/helsinki/grid-live").json()
    assert body["city_id"] == "helsinki"
    assert body["grid_live"] is None
    assert body["tso"] == "Fingrid"
    assert body["note"]


def test_grid_live_unknown_city_is_404():
    assert client.get("/cities/nowhereville/grid-live").status_code == 404


def test_create_run_on_helsinki_pack_completes():
    response = client.post(
        "/runs",
        json={
            "scenario_id": "tallinn_coldsnap", "controller_name": "tallinn_line_rotation",
            "max_ticks": 4, "city_id": "helsinki",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["city_id"] == "helsinki"

    status = _wait_for_run(body["run_id"])
    assert status["status"] == "completed", status.get("error")
    assert status["city_id"] == "helsinki"


def test_create_run_on_valencia_pack_with_its_own_scenario_completes():
    response = client.post(
        "/runs",
        json={
            "scenario_id": "valencia_blackout", "controller_name": "valencia_gensets_only",
            "max_ticks": 4, "city_id": "valencia",
        },
    )
    assert response.status_code == 200
    body = response.json()
    status = _wait_for_run(body["run_id"])
    assert status["status"] == "completed", status.get("error")
    assert status["city_id"] == "valencia"


def test_lumen_milp_run_on_helsinki_coldsnap_completes_and_report_names_the_right_city():
    """Phase B item 15 acceptance: a `lumen_milp` run on the Helsinki pack, through the API,
    16 ticks -- and the exercise report names Helsinki, not Tallinn."""
    response = client.post(
        "/runs",
        json={
            "scenario_id": "tallinn_coldsnap", "controller_name": "lumen_milp",
            "max_ticks": 16, "city_id": "helsinki",
        },
    )
    assert response.status_code == 200
    run_id = response.json()["run_id"]
    status = _wait_for_run(run_id, timeout_s=120.0)
    assert status["status"] == "completed", status.get("error")

    report = client.get(f"/runs/{run_id}/report.json")
    assert report.status_code == 200
    assert report.json()["city_name"] == "Helsinki"


def test_lumen_milp_run_on_valencia_blackout_completes_and_report_names_the_right_city():
    """Phase B item 15 acceptance: a `lumen_milp` run on the Valencia pack, through the API,
    16 ticks -- and the exercise report names Valencia, not Tallinn."""
    response = client.post(
        "/runs",
        json={
            "scenario_id": "valencia_blackout", "controller_name": "lumen_milp",
            "max_ticks": 16, "city_id": "valencia",
        },
    )
    assert response.status_code == 200
    run_id = response.json()["run_id"]
    status = _wait_for_run(run_id, timeout_s=120.0)
    assert status["status"] == "completed", status.get("error")

    report = client.get(f"/runs/{run_id}/report.json")
    assert report.status_code == 200
    assert report.json()["city_name"] == "Valencia"


def test_create_run_on_unknown_city_is_404():
    response = client.post(
        "/runs",
        json={"scenario_id": "tallinn_coldsnap", "controller_name": "tallinn_line_rotation",
              "city_id": "nowhereville"},
    )
    assert response.status_code == 404


def test_create_run_defaults_to_tallinn_when_city_id_omitted():
    response = client.post(
        "/runs",
        json={"scenario_id": "tallinn_coldsnap", "controller_name": "tallinn_line_rotation", "max_ticks": 2},
    )
    assert response.status_code == 200
    assert response.json()["city_id"] == "tallinn"


# --- S8 pilot round 3: scenario applicability (docs/briefs/S8-pilot-scenarios.md item 4) --------


def test_create_run_of_a_non_applicable_scenario_422s_with_the_reason():
    response = client.post(
        "/runs",
        json={
            "scenario_id": "tallinn_coldsnap", "controller_name": "tallinn_line_rotation",
            "max_ticks": 2, "city_id": "valencia",
        },
    )
    assert response.status_code == 422
    assert "cold-climate" in response.json()["detail"]


def test_create_run_of_a_non_applicable_scenario_succeeds_with_force():
    response = client.post(
        "/runs",
        json={
            "scenario_id": "tallinn_coldsnap", "controller_name": "tallinn_line_rotation",
            "max_ticks": 2, "city_id": "valencia", "force": True,
        },
    )
    assert response.status_code == 200


def test_forced_run_actually_builds_its_context_from_the_forced_city_not_the_default():
    """S8 pilot fix round 2 item 15: `response["city_id"]` alone only proves the request was
    echoed back, not that `build_context` actually ran against Valencia's own pack rather than
    silently falling back to Tallinn. Checks the real `Run.ctx.city` the manager built."""
    from lumen_sim.data.loaders import load_city

    real_valencia = load_city("valencia")
    real_tallinn = load_city("tallinn")
    assert len(real_valencia.cells) != len(real_tallinn.cells)  # a meaningful city to distinguish

    response = client.post(
        "/runs",
        json={
            "scenario_id": "tallinn_coldsnap", "controller_name": "tallinn_line_rotation",
            "max_ticks": 2, "city_id": "valencia", "force": True,
        },
    )
    run_id = response.json()["run_id"]

    from lumen_sim.api.routes_runs import manager as run_manager

    run = run_manager.get(run_id)
    assert run.ctx.city.id == "valencia"
    assert len(run.ctx.city.cells) == len(real_valencia.cells)


def test_list_scenarios_without_city_id_defaults_to_tallinn_and_omits_nothing():
    response = client.get("/scenarios")
    assert response.status_code == 200
    body = {s["id"]: s for s in response.json()}
    assert body["tallinn_coldsnap"]["applicable"] is True
    assert body["heatwave"]["applicable"] is False


def test_list_scenarios_for_valencia_matches_the_expected_applicability_matrix():
    response = client.get("/scenarios", params={"city_id": "valencia"})
    assert response.status_code == 200
    body = {s["id"]: s for s in response.json()}
    expected_not_applicable = {"tallinn_coldsnap", "chp_loss", "estlink_import_cap", "storm_multiday"}
    expected_applicable = {
        "valencia_blackout", "lviv_strike", "cyber_scada", "interconnector_loss",
        "aging_cable", "heatwave", "dana_flood",
    }
    for scenario_id in expected_not_applicable:
        assert body[scenario_id]["applicable"] is False, scenario_id
        assert body[scenario_id]["reason"]
    for scenario_id in expected_applicable:
        assert body[scenario_id]["applicable"] is True, scenario_id
        assert body[scenario_id]["reason"] is None


def test_list_scenarios_for_helsinki_gets_its_own_design_cold_temperature_in_the_title():
    response = client.get("/scenarios", params={"city_id": "helsinki"})
    body = {s["id"]: s for s in response.json()}
    assert body["tallinn_coldsnap"]["title"] == "Cold snap (-26 °C)"


def test_lumen_milp_heatwave_run_on_valencia_completes_with_a_kpi_summary():
    """DoD (docs/briefs/S8-pilot-scenarios.md): one `heatwave` run on Valencia through the API,
    16 ticks, `lumen_milp`, with its KPI summary."""
    response = client.post(
        "/runs",
        json={
            "scenario_id": "heatwave", "controller_name": "lumen_milp",
            "max_ticks": 16, "city_id": "valencia",
        },
    )
    assert response.status_code == 200
    run_id = response.json()["run_id"]
    status = _wait_for_run(run_id, timeout_s=120.0)
    assert status["status"] == "completed", status.get("error")
    assert status["city_id"] == "valencia"
    assert status["kpis"]


def test_lumen_milp_dana_flood_run_on_valencia_completes_with_a_kpi_summary():
    """DoD: one `dana_flood` run on Valencia through the API, 16 ticks, `lumen_milp`, with its KPI
    summary."""
    response = client.post(
        "/runs",
        json={
            "scenario_id": "dana_flood", "controller_name": "lumen_milp",
            "max_ticks": 16, "city_id": "valencia",
        },
    )
    assert response.status_code == 200
    run_id = response.json()["run_id"]
    status = _wait_for_run(run_id, timeout_s=120.0)
    assert status["status"] == "completed", status.get("error")
    assert status["city_id"] == "valencia"
    assert status["kpis"]
