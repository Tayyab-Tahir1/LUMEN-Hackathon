"""FastAPI layer: S8 everyday-mode data additions (docs/API.md "Everyday-mode data") --
`GET /consumers/{persona}`'s new fields and the profile-based `GET /citizen/profiles/{id}/everyday`."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from lumen_sim.api import routes_citizen
from lumen_sim.api.app import app
from lumen_sim.api.personas import PERSONAS
from lumen_sim.api.rate_limit import reset_rate_limits

client = TestClient(app)


@pytest.fixture(autouse=True)
def _reset_state():
    reset_rate_limits()
    routes_citizen.reset_citizen_store()
    yield


def _a_cell_id() -> str:
    return client.get("/cities/tallinn").json()["cells"][0]["id"]


def _profile_payload(cell_id: str, **overrides) -> dict:
    payload = {
        "name": "Kati Tamm", "address": "Narva mnt 5, Tallinn", "cell_id": cell_id,
        "district_id": "kesklinn", "outage_group": "3.2", "language": "et", "household_size": 3,
        "medical_dependency": False, "home_type": "flat", "heating": "district",
        "has_pv": False, "has_battery": False, "vehicle": None, "v2g": None,
    }
    payload.update(overrides)
    return payload


def test_consumer_persona_gains_carbon_and_week_on_week_for_every_persona():
    for persona_id in PERSONAS:
        body = client.get(f"/consumers/{persona_id}").json()
        assert len(body["carbon_g_per_kwh_by_hour"]) == 24
        assert all(v > 0 for v in body["carbon_g_per_kwh_by_hour"])
        assert set(body["week_on_week"]) == {"this_week_kwh", "last_week_kwh", "delta_pct"}
        assert body["week_on_week"]["this_week_kwh"] > 0


def test_consumer_persona_pv_forecast_present_only_with_pv():
    prosumer = client.get("/consumers/prosumer_pirita").json()
    assert prosumer["pv_forecast_kw"] is not None
    assert len(prosumer["pv_forecast_kw"]) == 24

    family = client.get("/consumers/family_kesklinn").json()
    assert family["pv_forecast_kw"] is None


def test_profile_everyday_unknown_profile_is_404():
    assert client.get("/citizen/profiles/not-a-profile/everyday").status_code == 404


def test_profile_everyday_without_token_is_403():
    cell_id = _a_cell_id()
    profile = client.post("/citizen/profiles", json=_profile_payload(cell_id)).json()
    assert client.get(f"/citizen/profiles/{profile['profile_id']}/everyday").status_code == 403


def test_profile_everyday_matches_persona_shape():
    cell_id = _a_cell_id()
    profile = client.post("/citizen/profiles", json=_profile_payload(cell_id)).json()

    r = client.get(
        f"/citizen/profiles/{profile['profile_id']}/everyday",
        headers={"X-Profile-Token": profile["profile_token"]},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["persona"] == profile["profile_id"]
    assert body["cell_id"] == cell_id
    assert len(body["consumption_kwh_by_hour"]) == 24
    assert len(body["carbon_g_per_kwh_by_hour"]) == 24
    assert body["ev_session"] is None
    assert body["pv_forecast_kw"] is None


def test_profile_everyday_reflects_vehicle_and_pv():
    cell_id = _a_cell_id()
    payload = _profile_payload(
        cell_id, has_pv=True, pv_kwp=4.5,
        vehicle={
            "model_id": "leaf-2022", "make": "Nissan", "model": "Leaf", "year": 2022,
            "battery_kwh": 40.0, "ac_kw": 6.6, "dc_kw": 50.0, "v2g_capable": True,
            "home_charger": "ac11", "usual_departure_time": "07:30", "min_soc_at_departure_pct": 60.0,
        },
    )
    profile = client.post("/citizen/profiles", json=payload).json()

    body = client.get(
        f"/citizen/profiles/{profile['profile_id']}/everyday",
        headers={"X-Profile-Token": profile["profile_token"]},
    ).json()
    assert body["ev_session"] is not None
    assert body["ev_session"]["kwh"] == 20.0  # half of the 40 kWh pack
    assert body["ev_session"]["next_departure"] == "07:30"
    assert body["pv_forecast_kw"] is not None
    assert len(body["pv_forecast_kw"]) == 24
    assert body["pv_production_kwh_by_hour"] is not None


def test_profile_everyday_household_size_scales_daily_kwh():
    cell_id = _a_cell_id()
    small = client.post("/citizen/profiles", json=_profile_payload(cell_id, household_size=1)).json()
    large = client.post("/citizen/profiles", json=_profile_payload(cell_id, household_size=6)).json()

    small_body = client.get(
        f"/citizen/profiles/{small['profile_id']}/everyday",
        headers={"X-Profile-Token": small["profile_token"]},
    ).json()
    large_body = client.get(
        f"/citizen/profiles/{large['profile_id']}/everyday",
        headers={"X-Profile-Token": large["profile_token"]},
    ).json()
    assert sum(large_body["consumption_kwh_by_hour"]) > sum(small_body["consumption_kwh_by_hour"])
