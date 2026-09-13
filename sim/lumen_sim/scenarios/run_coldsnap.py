"""S2 DoD script: runs `tallinn_coldsnap` for 72h under each current-practice baseline and prints
survival hours per tier, unserved (essential/comfort) kWh, the F3 demand-ratio sanity check, and
a one-line island-pooling summary. `PY -m lumen_sim.scenarios.run_coldsnap`.

For the S3 baselines-vs-Lumen comparison across both presets, see `run_compare`; the shared city
augmentation, DER fleet and baseline wiring live in `scenarios.assets`.

Deterministic: every input (demand synthesis, hazard timeline, controller decisions) is a pure
function of the committed snapshot and the scenario's fixed weather series -- no randomness.
"""

from __future__ import annotations

from lumen_sim.data.loaders import load_city
from lumen_sim.domain import Tier
from lumen_sim.engine.stepper import Stepper
from lumen_sim.scenarios.assets import (
    TALLINN_AVAILABLE_IMPORT_FRACTION,
    augment_with_synthetic_assets,
    build_baselines,
    build_der_fleet,
    citywide_demand_kw,
)
from lumen_sim.scenarios.base import tallinn_coldsnap

MILD_DAY_REFERENCE_TEMP_C = 10.0


def main() -> None:
    city = augment_with_synthetic_assets(load_city("tallinn"))
    scenario = tallinn_coldsnap(city)
    n_ticks = len(scenario.weather_series_c)
    coldest_temp_c = min(scenario.weather_series_c)

    mild_demand = citywide_demand_kw(city, MILD_DAY_REFERENCE_TEMP_C)
    cold_demand = citywide_demand_kw(city, coldest_temp_c)
    print(f"tallinn_coldsnap: {scenario.horizon_h}h, seed={scenario.seed}, {n_ticks} ticks")
    print(
        f"F3 sanity check: mild-day ({MILD_DAY_REFERENCE_TEMP_C}C) demand = {mild_demand:,.0f} kW, "
        f"coldsnap ({coldest_temp_c}C) demand = {cold_demand:,.0f} kW, "
        f"ratio = {cold_demand / mild_demand:.2f}x"
    )

    fleet = build_der_fleet(city, coldest_temp_c)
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
        grid_import_cap_kw=TALLINN_AVAILABLE_IMPORT_FRACTION * cold_demand,
    )

    for name, controller in build_baselines(city, fleet).items():
        result = stepper.run(controller, n_ticks=n_ticks)
        print(f"\n== {name} ==")
        for tier in Tier:
            print(
                f"  {tier.value}: survival {result.survival_hours_by_tier[tier]:6.2f} h, "
                f"essential-unserved {result.essential_shed_kwh_by_tier[tier]:10.1f} kWh, "
                f"comfort-unserved {result.comfort_shed_kwh_by_tier[tier]:10.1f} kWh"
            )
        print(
            f"  islands: max pooled size {result.max_island_cell_count} cell(s), "
            f"active in {result.ticks_with_active_pooling}/{n_ticks} ticks"
        )


if __name__ == "__main__":
    main()
