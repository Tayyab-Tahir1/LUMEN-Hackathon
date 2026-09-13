"""Powerflow validation across every case-library preset (S4-fixes review, docs/briefs/S4-fixes.md).

For every preset in `scenarios.library.PRESETS`, under both its own current-practice baseline and
the Lumen MILP controller: `validate_dispatch` must converge with an empty violation list on a
normally-supplied tick (tick 2), and must not raise on the first tick with any outage (a preset
with no cell hazard at all -- `estlink_import_cap` -- never has one within the sampled horizon, so
it is checked at tick 2 only, which is documented per-preset in the assertion message).
"""

from __future__ import annotations

import pytest

from lumen_sim.api.powerflow_glue import asset_injections_kw, cell_loads_kw
from lumen_sim.data.loaders import load_city
from lumen_sim.engine.stepper import Stepper
from lumen_sim.powerflow.network import build_city_network
from lumen_sim.powerflow.validate import validate_dispatch
from lumen_sim.scenarios.assets import (
    augment_with_synthetic_assets,
    build_baselines,
    build_der_fleet,
    build_milp_controller,
)
from lumen_sim.scenarios.library import PRESETS

N_TICKS = 8  # enough to observe the first outage tick for every preset that has one within this window
ENERGISED_TICK = 2

CITY = augment_with_synthetic_assets(load_city("tallinn"))
ALL_CELL_IDS = frozenset(c.id for c in CITY.cells)


def _run_ticks(scenario, fleet, controller, n_ticks):
    stepper = Stepper(
        city=CITY, hazard_events=scenario.hazard_events, weather_by_tick=scenario.weather_series_c,
        start=scenario.start, gensets=fleet.gensets, ev_clusters=fleet.ev_clusters, batteries=fleet.batteries,
        autonomous_backup_ids=frozenset(b.id for b in fleet.batteries),
        asset_host_site_ids=fleet.host_site_ids,
        grid_import_cap_kw=None, damaged_edges=scenario.damaged_edges,
    )
    ticks = []
    stepper.run(controller, n_ticks, on_tick=ticks.append)
    return ticks


def _first_outage_tick(ticks):
    """First tick with any de-energised or forced-off cell, or `None` if this preset stays fully
    grid-connected for the whole sampled window (e.g. `estlink_import_cap`, which never cuts a
    cell -- it only caps import capacity)."""
    for record in ticks:
        if len(record.energised_cell_ids) < len(ALL_CELL_IDS) or record.forced_off_cell_ids:
            return record
    return None


@pytest.mark.slow
@pytest.mark.parametrize("preset_id", sorted(PRESETS))
def test_powerflow_converges_across_presets(preset_id):
    preset = PRESETS[preset_id]
    scenario = preset.build(CITY)
    fleet = build_der_fleet(CITY, min(scenario.weather_series_c))
    baseline = build_baselines(CITY, fleet)[preset.current_practice_baseline]
    milp = build_milp_controller(CITY, fleet, start=scenario.start)
    network = build_city_network(CITY)

    report = {}
    for name, controller in (("baseline", baseline), ("lumen_milp", milp)):
        ticks = _run_ticks(scenario, fleet, controller, N_TICKS)
        energised = ticks[ENERGISED_TICK]
        result = validate_dispatch(
            network.net, network.lv_bus_by_cell, cell_loads_kw(energised), asset_injections_kw(energised),
        )
        assert result.converged, f"{preset_id}/{name} tick {ENERGISED_TICK}: {result.violations}"
        assert result.violations == [], f"{preset_id}/{name} tick {ENERGISED_TICK}: {result.violations}"
        voltages = list(result.bus_voltages_pu.values())
        loadings = list(result.line_loadings_pct.values())
        report[name] = {
            "converged": result.converged,
            "min_pu": min(voltages) if voltages else None,
            "max_pu": max(voltages) if voltages else None,
            "max_loading_pct": max(loadings) if loadings else None,
        }

        dark = _first_outage_tick(ticks)
        if dark is not None:
            dark_result = validate_dispatch(
                network.net, network.lv_bus_by_cell, cell_loads_kw(dark), asset_injections_kw(dark),
            )
            assert dark_result.converged, (
                f"{preset_id}/{name} first-outage tick {dark.tick}: {dark_result.violations}"
            )

    print(f"\n{preset_id}: {report}")
