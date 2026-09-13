"""M6: standalone capacity-gap endpoints -- no full run needed to get the pitch-slide number."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from lumen_sim.api.app import app
from lumen_sim.api.rate_limit import reset_rate_limits

client = TestClient(app)

_EXPECTED_FIELDS = {"worst_hour", "demand_kw", "gensets_kw", "v2g_kw", "backup_packs_kw", "gap_kw"}


@pytest.fixture(autouse=True)
def _reset_rate_limits():
    reset_rate_limits()
    yield


def test_scenario_capacity_gap_needs_no_run():
    r = client.get("/scenarios/tallinn_coldsnap/capacity-gap")
    assert r.status_code == 200
    body = r.json()
    assert _EXPECTED_FIELDS <= set(body)
    assert isinstance(body["gap_kw"], float)


def test_scenario_capacity_gap_unknown_scenario_is_404():
    r = client.get("/scenarios/not-a-scenario/capacity-gap")
    assert r.status_code == 404


def test_run_capacity_gap_works_before_any_ticks_are_computed():
    r = client.post("/runs", json={
        "scenario_id": "tallinn_coldsnap", "controller_name": "tallinn_line_rotation", "max_ticks": 3,
    })
    assert r.status_code == 200
    run_id = r.json()["run_id"]

    # Deliberately do NOT wait for the run to finish -- capacity_gap must not need any TickRecords.
    gap = client.get(f"/runs/{run_id}/capacity-gap")
    assert gap.status_code == 200
    body = gap.json()
    assert _EXPECTED_FIELDS <= set(body)


def test_run_capacity_gap_unknown_run_is_404():
    r = client.get("/runs/does-not-exist/capacity-gap")
    assert r.status_code == 404


def test_scenario_and_run_capacity_gap_agree_for_the_same_scenario():
    scenario_gap = client.get("/scenarios/tallinn_coldsnap/capacity-gap").json()
    r = client.post("/runs", json={
        "scenario_id": "tallinn_coldsnap", "controller_name": "tallinn_line_rotation", "max_ticks": 1,
    })
    run_id = r.json()["run_id"]
    run_gap = client.get(f"/runs/{run_id}/capacity-gap").json()
    assert scenario_gap == run_gap


def test_tallinn_coldsnap_capacity_gap_includes_the_documented_lever_breakdown():
    """docs/MODEL.md §10a's lever table is worked out for `tallinn_coldsnap` specifically -- both
    the standalone scenario endpoint and the run-level one must expose it."""
    body = client.get("/scenarios/tallinn_coldsnap/capacity-gap").json()
    assert body["levers"] is not None
    labels = {lv["label"] for lv in body["levers"]}
    assert any("bus depot" in label for label in labels)
    assert any("Private V2G" in label for label in labels)
    assert any("water works" in label for label in labels)
    assert all(isinstance(lv["added_kw"], float) for lv in body["levers"])
    assert all(lv["closes_gap_alone"] is False for lv in body["levers"])

    r = client.post("/runs", json={
        "scenario_id": "tallinn_coldsnap", "controller_name": "tallinn_line_rotation", "max_ticks": 1,
    })
    run_gap = client.get(f"/runs/{r.json()['run_id']}/capacity-gap").json()
    assert run_gap["levers"] == body["levers"]


def test_lviv_strike_capacity_gap_has_no_lever_breakdown_but_base_fields_work():
    """`lviv_strike` has a worked base capacity-gap number in docs/MODEL.md §10a but no lever
    table -- M6 exposes levers "where known", not fabricated for every scenario."""
    body = client.get("/scenarios/lviv_strike/capacity-gap").json()
    assert _EXPECTED_FIELDS <= set(body)
    assert body["levers"] is None

    r = client.post("/runs", json={
        "scenario_id": "lviv_strike", "controller_name": "lviv_groups_diesel", "max_ticks": 1,
    })
    run_gap = client.get(f"/runs/{r.json()['run_id']}/capacity-gap").json()
    assert run_gap["levers"] is None
