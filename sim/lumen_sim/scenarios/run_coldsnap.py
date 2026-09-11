"""DoD script: runs `tallinn_coldsnap` for 72h under each current-practice baseline and prints
survival hours per tier, unserved (essential/comfort) kWh, the F3 demand-ratio sanity check, and
a one-line island-pooling summary. `PY -m lumen_sim.scenarios.run_coldsnap`.

Deterministic: every input (demand synthesis, hazard timeline, controller decisions) is a pure
function of the committed snapshot and the scenario's fixed weather series -- no randomness.
"""

from __future__ import annotations

from datetime import datetime

from lumen_sim.data.loaders import load_city
from lumen_sim.data.partition import GROUP_IDS
from lumen_sim.data.synth_fleet import (
    build_city_fleet_clusters,
    build_hospital_gensets,
    build_private_ev_clusters,
    build_resilience_centre_gensets,
    build_synthetic_t0d_sites,
)
from lumen_sim.data.synth_loads import cell_demand_kw
from lumen_sim.domain import City, Tier
from lumen_sim.engine.baselines import Controller, LvivGroupsDiesel, TallinnLineRotation, ValenciaGensetsOnly
from lumen_sim.engine.scheduler import RotatingScheduler
from lumen_sim.engine.stepper import Stepper
from lumen_sim.scenarios.base import tallinn_coldsnap

MILD_DAY_REFERENCE_TEMP_C = 10.0

# C2: Elektrilevi retains only a fraction of pre-crisis peak import capacity during the coldsnap
# event -- the rest is the deficit `TallinnLineRotation` must rotate-shed. Not given by the brief;
# a documented assumption (see docs/DATA.md) so the fixed rotation logic has something real to do
# in this DoD run, rather than a hypothetical import cap that never binds.
TALLINN_AVAILABLE_IMPORT_FRACTION = 0.6


def _augment_with_synthetic_assets(city: City) -> City:
    """Adds synthetic T0-D sites (sirens/ESTER radio/resilience centres) to the run's site list."""
    synthetic_sites = build_synthetic_t0d_sites(city)
    return city.model_copy(update={"sites": tuple(city.sites) + synthetic_sites})


def _critical_cell_ids(city: City) -> frozenset[str]:
    return frozenset(s.cell_id for s in city.sites if s.tier in (Tier.T0, Tier.T0D))


def _citywide_demand_kw(city: City, temp_c: float) -> float:
    sites_by_cell: dict[str, list] = {}
    for site in city.sites:
        sites_by_cell.setdefault(site.cell_id, []).append(site)
    reference_time = datetime(2026, 1, 15, 12, 0)
    total = 0.0
    for cell in city.cells:
        demand = cell_demand_kw(cell, sites_by_cell.get(cell.id, ()), reference_time, temp_c, city.id)
        total += sum(d.total_kw for d in demand.values())
    return total


def build_baselines(city: City) -> dict[str, Controller]:
    """Every genset (hospital + resilience-centre) exists on the shared `Stepper`; each controller
    is scoped, via `genset_ids`, to only the ones it's allowed to command (M1: Valencia commands
    hospital gensets only, matching its real-world scope)."""
    critical_cell_ids = _critical_cell_ids(city)
    hospital_ids = frozenset(g.id for g in build_hospital_gensets(city, 0.0))
    all_genset_ids = frozenset(
        g.id for g in build_hospital_gensets(city, 0.0) + build_resilience_centre_gensets(city, 0.0)
    )

    tallinn = TallinnLineRotation(critical_cell_ids=critical_cell_ids)
    valencia = ValenciaGensetsOnly(genset_ids=hospital_ids)

    scheduler = RotatingScheduler(group_ids=GROUP_IDS, n_groups_off=2, block_ticks=8)
    cell_group_id = {c.id: c.group_id for c in city.cells}
    lviv = LvivGroupsDiesel(scheduler=scheduler, cell_group_id=cell_group_id, genset_ids=all_genset_ids)

    return {
        "tallinn_line_rotation": tallinn,
        "valencia_gensets_only": valencia,
        "lviv_groups_diesel": lviv,
    }


def main() -> None:
    city = _augment_with_synthetic_assets(load_city("tallinn"))
    scenario = tallinn_coldsnap(city)
    n_ticks = len(scenario.weather_series_c)
    coldest_temp_c = min(scenario.weather_series_c)

    mild_demand = _citywide_demand_kw(city, MILD_DAY_REFERENCE_TEMP_C)
    cold_demand = _citywide_demand_kw(city, coldest_temp_c)
    ratio = cold_demand / mild_demand
    print(f"tallinn_coldsnap: {scenario.horizon_h}h, seed={scenario.seed}, {n_ticks} ticks")
    print(
        f"F3 sanity check: mild-day ({MILD_DAY_REFERENCE_TEMP_C}C) demand = {mild_demand:,.0f} kW, "
        f"coldsnap ({coldest_temp_c}C) demand = {cold_demand:,.0f} kW, ratio = {ratio:.2f}x"
    )

    gensets = build_hospital_gensets(city, coldest_temp_c) + build_resilience_centre_gensets(
        city, coldest_temp_c
    )
    ev_clusters = build_private_ev_clusters(city) + build_city_fleet_clusters(city)
    stepper = Stepper(
        city=city,
        hazard_events=scenario.hazard_events,
        weather_by_tick=scenario.weather_series_c,
        start=scenario.start,
        gensets=gensets,
        ev_clusters=ev_clusters,
        grid_import_cap_kw=TALLINN_AVAILABLE_IMPORT_FRACTION * cold_demand,
    )

    for name, controller in build_baselines(city).items():
        result = stepper.run(controller, n_ticks=n_ticks)
        print(f"\n== {name} ==")
        for tier in Tier:
            survival_h = result.survival_hours_by_tier[tier]
            essential_unserved = result.essential_shed_kwh_by_tier[tier]
            comfort_unserved = result.comfort_shed_kwh_by_tier[tier]
            print(
                f"  {tier.value}: survival {survival_h:6.2f} h, "
                f"essential-unserved {essential_unserved:10.1f} kWh, "
                f"comfort-unserved {comfort_unserved:10.1f} kWh"
            )
        print(
            f"  islands: max pooled size {result.max_island_cell_count} cell(s), "
            f"active in {result.ticks_with_active_pooling}/{n_ticks} ticks"
        )


if __name__ == "__main__":
    main()
