"""Historical case library (docs/PLAN.md §6.4): every preset loads and runs a few ticks under its
current-practice baseline and the Lumen MILP controller without error."""

from __future__ import annotations

import pytest

from lumen_sim.data.loaders import load_city
from lumen_sim.engine.stepper import ScenarioResult, Stepper
from lumen_sim.scenarios.assets import (
    augment_with_synthetic_assets,
    build_baselines,
    build_der_fleet,
    build_milp_controller,
)
from lumen_sim.scenarios.library import PRESETS, get_preset, list_presets

SMOKE_TICKS = 4


def _make_stepper(city, scenario, fleet):
    return Stepper(
        city=city,
        hazard_events=scenario.hazard_events,
        weather_by_tick=scenario.weather_series_c,
        start=scenario.start,
        gensets=fleet.gensets,
        ev_clusters=fleet.ev_clusters,
        batteries=fleet.batteries,
        autonomous_backup_ids=frozenset(b.id for b in fleet.batteries),
        asset_host_site_ids=fleet.host_site_ids,
        grid_import_cap_kw=scenario.grid_import_cap_kw,
        damaged_edges=scenario.damaged_edges,
    )


@pytest.fixture(scope="module")
def tallinn_city():
    return augment_with_synthetic_assets(load_city("tallinn"))


def test_registry_has_all_eight_presets():
    assert set(PRESETS) == {
        "tallinn_coldsnap",
        "lviv_strike",
        "valencia_blackout",
        "cyber_scada",
        "estlink_import_cap",
        "storm_multiday",
        "aging_cable",
        "chp_loss",
    }
    assert list_presets() and len(list_presets()) == len(PRESETS)


def test_get_preset_raises_for_unknown_id():
    with pytest.raises(KeyError):
        get_preset("not_a_real_preset")


def test_every_preset_baseline_is_a_real_baseline_key(tallinn_city):
    fleet = build_der_fleet(tallinn_city, coldest_temp_c=-25.0)
    baseline_names = set(build_baselines(tallinn_city, fleet))
    for preset in list_presets():
        assert preset.current_practice_baseline in baseline_names, preset.id


@pytest.mark.parametrize("preset_id", list(PRESETS))
def test_preset_runs_under_its_baseline(tallinn_city, preset_id):
    preset = get_preset(preset_id)
    scenario = preset.build(tallinn_city)
    fleet = build_der_fleet(tallinn_city, coldest_temp_c=min(scenario.weather_series_c))
    controller = build_baselines(tallinn_city, fleet)[preset.current_practice_baseline]
    stepper = _make_stepper(tallinn_city, scenario, fleet)

    result = stepper.run(controller, n_ticks=SMOKE_TICKS)

    assert isinstance(result, ScenarioResult)


@pytest.mark.parametrize("preset_id", list(PRESETS))
def test_preset_runs_under_milp(tallinn_city, preset_id):
    preset = get_preset(preset_id)
    scenario = preset.build(tallinn_city)
    fleet = build_der_fleet(tallinn_city, coldest_temp_c=min(scenario.weather_series_c))
    controller = build_milp_controller(tallinn_city, fleet, start=scenario.start)
    stepper = _make_stepper(tallinn_city, scenario, fleet)

    result = stepper.run(controller, n_ticks=SMOKE_TICKS)

    assert isinstance(result, ScenarioResult)


def test_preset_metadata_is_populated():
    for preset in list_presets():
        assert preset.event_name
        assert preset.event_date
        assert preset.narrative
        assert preset.as_happened_summary
