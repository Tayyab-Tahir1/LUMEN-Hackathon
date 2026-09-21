"""Tests for `lumen_sim.report.build.build_report_data`, against a real 16-tick engine run on the
committed Helsinki pack (a duck-typed `SimpleNamespace` stands in for `api.runs.Run` so this stays
independent of the run registry/HTTP layer -- `build_report_data` only reads attributes off it).
"""

import itertools
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from lumen_sim.data.loaders import load_city
from lumen_sim.engine.stepper import Stepper
from lumen_sim.optim.heuristic import HeuristicFallback
from lumen_sim.report.build import _REPORT_DATA_CACHE, build_report_data
from lumen_sim.scenarios.assets import augment_with_synthetic_assets, build_der_fleet
from lumen_sim.scenarios.base import tallinn_coldsnap

N_TICKS = 16
_run_id_counter = itertools.count(1)


@pytest.fixture(autouse=True)
def _clear_report_cache():
    """Every `_fake_run()` gets a unique id (see below), so this isn't load-bearing for this
    module's own isolation -- but `build_report_data`'s cache is module-global process state, and
    leaving stale entries in it after a test module runs would be a footgun for whatever runs
    next in the same pytest session."""
    yield
    _REPORT_DATA_CACHE.clear()


def _fake_run(
    city_id: str = "helsinki", controller_name: str = "heuristic", actions: list | None = None,
    run_id: str | None = None,
):
    city = augment_with_synthetic_assets(load_city(city_id))
    scenario = tallinn_coldsnap(city)
    fleet = build_der_fleet(city, coldest_temp_c=min(scenario.weather_series_c))
    stepper = Stepper(
        city=city,
        hazard_events=scenario.hazard_events,
        weather_by_tick=scenario.weather_series_c,
        start=scenario.start,
        gensets=fleet.gensets,
        ev_clusters=fleet.ev_clusters,
        batteries=fleet.batteries,
        autonomous_backup_ids=frozenset(b.id for b in fleet.batteries),
        asset_host_site_ids=fleet.host_site_ids,
    )
    ticks = []
    result = stepper.run(HeuristicFallback(), n_ticks=N_TICKS, on_tick=ticks.append)
    ctx = SimpleNamespace(
        scenario_id="tallinn_coldsnap", city=city, scenario=scenario, fleet=fleet,
        grid_import_cap_kw=None,
    )
    return SimpleNamespace(
        id=run_id or f"run-test-{next(_run_id_counter)}",
        scenario_id="tallinn_coldsnap",
        controller_name=controller_name,
        n_ticks=N_TICKS,
        status="completed",
        result=result,
        ctx=ctx,
        ticks=ticks,
        actions_log=actions or [],
    )


def test_incomplete_run_raises():
    run = _fake_run()
    run.status = "running"
    with pytest.raises(ValueError, match="not completed"):
        build_report_data(run)


def test_report_data_has_survival_hours_for_every_tier():
    data = build_report_data(_fake_run(run_id="run-survival-hours"))
    assert data.run_id == "run-survival-hours"
    assert set(data.survival_hours_by_tier) >= {"T0D", "T0", "T1", "T2", "T3", "T4"}
    assert data.narrative  # tallinn_coldsnap is in PRESETS, so a real narrative is returned


def test_report_compares_against_current_practice_baseline_when_run_uses_a_different_controller():
    data = build_report_data(_fake_run(controller_name="heuristic"))
    # tallinn_coldsnap's current-practice baseline is tallinn_line_rotation; this run used the
    # heuristic controller instead, so a compare should have been computed.
    assert data.compare is not None
    assert data.compare.baseline_name == "tallinn_line_rotation"
    assert set(data.compare.survival_hours_by_tier) >= {"T0", "T0D"}


def test_no_compare_when_run_already_is_the_baseline():
    data = build_report_data(_fake_run(controller_name="tallinn_line_rotation"))
    assert data.compare is None


def test_actions_log_is_carried_through():
    action = SimpleNamespace(
        action_id="a1", decision="approved", tick=3, note="test note", decided_at=datetime.now(UTC)
    )
    data = build_report_data(_fake_run(actions=[action]))
    assert data.actions == [
        {
            "action_id": "a1",
            "decision": "approved",
            "tick": 3,
            "note": "test note",
            "decided_at": action.decided_at.isoformat(),
        }
    ]


def test_build_report_data_is_cached_per_run(monkeypatch):
    import lumen_sim.report.build as build_module

    call_count = 0
    original = build_module._compare_against_current_practice

    def counting_compare(run):
        nonlocal call_count
        call_count += 1
        return original(run)

    monkeypatch.setattr(build_module, "_compare_against_current_practice", counting_compare)

    run = _fake_run(run_id="run-cache-test")
    first = build_report_data(run)
    second = build_report_data(run)

    assert call_count == 1  # the expensive baseline re-simulation ran exactly once
    assert first is second  # same cached object, not just equal


def test_checkins_is_none_when_citizen_router_has_no_matching_run():
    data = build_report_data(_fake_run())
    # `get_run_welfare` 404s for an unknown run id ("run-test-1" was never created via RunManager),
    # which `_checkins_summary` treats as "no check-ins" rather than propagating the error.
    assert data.checkins is None
