"""`GET /cities/{id}/ders`: DER inventory for the Tallinn twin (docs/API.md)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from lumen_sim.api.app import app
from lumen_sim.api.der_inventory import DEFAULT_SCENARIO_ID, build_der_inventory
from lumen_sim.api.rate_limit import reset_rate_limits
from lumen_sim.api.registry import build_context

client = TestClient(app)

_ASSET_FIELDS = {
    "asset_id", "cell_id", "kind", "fleet_type", "n_vehicles", "capacity_kwh", "v2g_share",
    "v2g_pool_kwh", "charger_kw", "power_kw", "fuel_hours", "site_id",
}


@pytest.fixture(autouse=True)
def _reset_rate_limits():
    reset_rate_limits()
    yield


def test_endpoint_returns_the_default_coldsnap_fleet():
    r = client.get("/cities/tallinn/ders")
    assert r.status_code == 200
    body = r.json()
    assert body["city_id"] == "tallinn"
    assert body["scenario_id"] == DEFAULT_SCENARIO_ID == "tallinn_coldsnap"
    assert body["ders"]
    assert _ASSET_FIELDS <= set(body["ders"][0])


def test_unknown_city_is_404():
    assert client.get("/cities/nowhere/ders").status_code == 404


def test_unknown_scenario_is_404():
    r = client.get("/cities/tallinn/ders", params={"scenario_id": "not-a-scenario"})
    assert r.status_code == 404


def test_every_kind_present_has_the_documented_fields_populated():
    body = client.get("/cities/tallinn/ders").json()
    by_kind = {row["kind"]: row for row in body["ders"]}
    assert {"ev_cluster", "battery", "genset"} <= set(by_kind)

    ev_row = next(r for r in body["ders"] if r["kind"] == "ev_cluster" and r["fleet_type"] == "bus")
    assert ev_row["n_vehicles"] > 0
    assert ev_row["capacity_kwh"] > 0
    assert ev_row["v2g_pool_kwh"] == pytest.approx(ev_row["capacity_kwh"] * ev_row["v2g_share"])
    assert ev_row["charger_kw"] > 0
    assert ev_row["power_kw"] > 0
    assert ev_row["site_id"] is None  # EV clusters are never site-hosted (V2H/depot only)

    battery_row = by_kind["battery"]
    assert battery_row["capacity_kwh"] > 0
    assert battery_row["power_kw"] > 0
    assert battery_row["fleet_type"] is None
    assert battery_row["site_id"] is not None  # T0-D backup packs are always site-hosted

    genset_row = by_kind["genset"]
    assert genset_row["power_kw"] > 0
    assert genset_row["fuel_hours"] > 0
    assert genset_row["capacity_kwh"] is None
    assert genset_row["site_id"] is not None  # hospital/resilience-centre gensets are site-hosted

    # no PV asset kind is synthesised anywhere in the engine today (docs/API.md)
    assert "pv" not in by_kind
    assert body["summary"]["pv_capacity_kwp"] == 0.0


def test_summary_totals_match_a_hand_sum_of_the_rows():
    body = client.get("/cities/tallinn/ders").json()
    ders, summary = body["ders"], body["summary"]

    for fleet_totals in summary["by_fleet_type"]:
        kind, fleet_type = "ev_cluster", fleet_totals["fleet_type"]
        rows = [r for r in ders if r["kind"] == kind and r["fleet_type"] == fleet_type]
        assert fleet_totals["n_vehicles"] == sum(r["n_vehicles"] for r in rows)
        assert fleet_totals["capacity_kwh"] == pytest.approx(sum(r["capacity_kwh"] for r in rows))
        assert fleet_totals["power_kw"] == pytest.approx(sum(r["power_kw"] for r in rows))

    battery_rows = [r for r in ders if r["kind"] == "battery"]
    assert summary["battery_capacity_kwh"] == pytest.approx(sum(r["capacity_kwh"] for r in battery_rows))
    assert summary["battery_power_kw"] == pytest.approx(sum(r["power_kw"] for r in battery_rows))

    genset_rows = [r for r in ders if r["kind"] == "genset"]
    assert summary["genset_power_kw"] == pytest.approx(sum(r["power_kw"] for r in genset_rows))
    assert summary["genset_count"] == len(genset_rows)


def test_scenario_id_changes_genset_sizing_but_not_the_ev_fleet():
    """Gensets/backup batteries are sized off the scenario's coldest hour (`build_der_fleet`'s
    `coldest_temp_c`); the EV fleet is derived from the city alone and does not vary by scenario."""
    coldsnap = build_der_inventory("tallinn", build_context("tallinn_coldsnap"))
    lviv = build_der_inventory("tallinn", build_context("lviv_strike"))

    coldsnap_ev = sorted(r.asset_id for r in coldsnap.ders if r.kind == "ev_cluster")
    lviv_ev = sorted(r.asset_id for r in lviv.ders if r.kind == "ev_cluster")
    assert coldsnap_ev == lviv_ev

    coldsnap_genset_kw = {r.asset_id: r.power_kw for r in coldsnap.ders if r.kind == "genset"}
    lviv_genset_kw = {r.asset_id: r.power_kw for r in lviv.ders if r.kind == "genset"}
    assert coldsnap_genset_kw != lviv_genset_kw
