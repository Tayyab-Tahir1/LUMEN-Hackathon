"""S3 DoD script: `tallinn_coldsnap` and `lviv_strike` under the three current-practice baselines
AND the Lumen MILP controller, on identical cities, fleets and hazard timelines.

`PY -m lumen_sim.scenarios.run_compare`. Prints, per preset and controller: survival hours per
tier, unserved essential/comfort kWh, EV kWh discharged by fleet type, genset fuel burned, and --
for the MILP -- per-tick solve-time statistics and any heuristic fallbacks. The survival-hours
column is the headline delta. Every baseline leaves the EV fleet untouched (none of the three real
practices uses V2G) and islands site-locally -- each DER feeds only its own site, as it is wired
today -- so the difference is what coordinated DER dispatch and islanding buy (docs/ENGINE.md).

Deterministic: every input is a pure function of the committed snapshot and each scenario's fixed
weather series. The only non-determinism is wall-clock solve time.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from datetime import timedelta

from lumen_sim.data.loaders import load_city
from lumen_sim.data.synth_fleet import cold_weather_capacity_factor
from lumen_sim.data.synth_loads import cell_demand_kw
from lumen_sim.domain import City, FleetType, Tier
from lumen_sim.engine.baselines import Controller
from lumen_sim.engine.clock import TICK_MINUTES, TICKS_PER_HOUR
from lumen_sim.engine.stepper import ScenarioResult, Stepper
from lumen_sim.optim.controller import MilpController
from lumen_sim.scenarios.assets import (
    TALLINN_AVAILABLE_IMPORT_FRACTION,
    DerFleet,
    augment_with_synthetic_assets,
    build_baselines,
    build_der_fleet,
    build_milp_controller,
    citywide_demand_kw,
)
from lumen_sim.scenarios.base import Scenario, lviv_strike, tallinn_coldsnap

LUMEN_CONTROLLER_NAME = "lumen_milp"
CRITICAL_TIERS = (Tier.T0D, Tier.T0, Tier.T1)


@dataclass(frozen=True)
class PresetRun:
    """One preset ready to replay: the scenario, the city it runs on, and the shared DER fleet."""

    name: str
    scenario: Scenario
    city: City
    fleet: DerFleet
    grid_import_cap_kw: float | None


def build_presets() -> tuple[PresetRun, ...]:
    """Both S2 presets on the committed Tallinn twin.

    `lviv_strike` is replayed on the Tallinn city as well -- no Lviv snapshot exists yet (S8 adds
    the city configs), so this is "the Lviv strike pattern on the Tallinn twin", not Lviv. Both
    presets get the same import-capacity assumption so the four controllers face identical supply.
    """
    city = augment_with_synthetic_assets(load_city("tallinn"))
    presets = []
    for name, factory in (("tallinn_coldsnap", tallinn_coldsnap), ("lviv_strike", lviv_strike)):
        scenario = factory(city)
        coldest_temp_c = min(scenario.weather_series_c)
        presets.append(
            PresetRun(
                name=name,
                scenario=scenario,
                city=city,
                fleet=build_der_fleet(city, coldest_temp_c),
                grid_import_cap_kw=TALLINN_AVAILABLE_IMPORT_FRACTION
                * citywide_demand_kw(city, coldest_temp_c),
            )
        )
    return tuple(presets)


def build_controllers(preset: PresetRun) -> dict[str, Controller]:
    controllers: dict[str, Controller] = dict(build_baselines(preset.city, preset.fleet))
    controllers[LUMEN_CONTROLLER_NAME] = build_milp_controller(
        preset.city, preset.fleet, start=preset.scenario.start
    )
    return controllers


def make_stepper(preset: PresetRun) -> Stepper:
    return Stepper(
        city=preset.city,
        hazard_events=preset.scenario.hazard_events,
        weather_by_tick=preset.scenario.weather_series_c,
        start=preset.scenario.start,
        gensets=preset.fleet.gensets,
        ev_clusters=preset.fleet.ev_clusters,
        batteries=preset.fleet.batteries,
        autonomous_backup_ids=frozenset(b.id for b in preset.fleet.batteries),
        asset_host_site_ids=preset.fleet.host_site_ids,
        grid_import_cap_kw=preset.grid_import_cap_kw,
        damaged_edges=preset.scenario.damaged_edges,
    )


def _print_survival_table(result: ScenarioResult) -> None:
    for tier in Tier:
        print(
            f"    {tier.value:>3}: survival {result.survival_hours_by_tier[tier]:6.2f} h "
            f"(strict {result.strict_survival_hours_by_tier[tier]:6.2f} h), "
            f"essential-unserved {result.essential_shed_kwh_by_tier[tier]:12.1f} kWh, "
            f"comfort-unserved {result.comfort_shed_kwh_by_tier[tier]:12.1f} kWh"
        )


def _print_der_usage(result: ScenarioResult) -> None:
    discharged = result.ev_discharged_kwh_by_fleet_type
    fleet_summary = ", ".join(
        f"{fleet_type.value} {discharged.get(fleet_type, 0.0):,.0f}" for fleet_type in FleetType
    )
    print(f"    EV discharged (kWh): {fleet_summary}")
    print(
        f"    T0-D backup packs discharged: {result.battery_discharged_kwh:,.0f} kWh; "
        f"genset fuel burned: {result.genset_fuel_kwh_used:,.0f} kWh"
    )
    print(
        f"    import cap enforced by Stepper: {result.import_cap_shed_kwh:,.0f} kWh shed "
        f"over {result.ticks_import_cap_enforced} tick(s)"
    )
    print(
        f"    islands: max pooled size {result.max_island_cell_count} cell(s), "
        f"active in {result.ticks_with_active_pooling} tick(s)"
    )


def _print_solve_stats(controller: Controller) -> None:
    if not isinstance(controller, MilpController) or not controller.solve_seconds:
        return
    wall = controller.solve_seconds
    search = controller.search_seconds
    print(
        f"    solve time: HiGHS search mean {statistics.mean(search):.3f} s, max {max(search):.3f} s; "
        f"wall incl. model translation mean {statistics.mean(wall):.3f} s, max {max(wall):.3f} s "
        f"over {len(wall)} tick(s); heuristic fallbacks: {controller.fallback_count}"
    )


def capacity_gap_line(preset: PresetRun) -> str:
    """T0-D+T0+T1 essential demand vs the DER power available, at the hour where the gap is worst.

    DER = rated genset kW + EV discharge rating at that hour's plug-in availability and temperature
    + backup-pack discharge rating. Power only: a positive gap means the critical tiers cannot all
    be carried at that hour even with every asset committed, whatever the controller does.
    """
    sites_by_cell: dict[str, list] = {}
    for site in preset.city.sites:
        sites_by_cell.setdefault(site.cell_id, []).append(site)
    weather = preset.scenario.weather_series_c
    gensets_kw = sum(g.kw for g in preset.fleet.gensets)
    packs_kw = sum(b.p_discharge_kw for b in preset.fleet.batteries)
    worst = None
    for tick in range(0, len(weather), TICKS_PER_HOUR):
        tick_time = preset.scenario.start + timedelta(minutes=TICK_MINUTES * tick)
        demand_kw = sum(
            demand[tier].essential_kw
            for cell in preset.city.cells
            for demand in [cell_demand_kw(cell, sites_by_cell.get(cell.id, ()), tick_time, weather[tick],
                                          preset.city.id)]
            for tier in CRITICAL_TIERS
        )
        cold = cold_weather_capacity_factor(weather[tick])
        v2g_kw = sum(
            c.p_discharge_kw_total * c.availability_by_hour[tick_time.hour] * cold
            for c in preset.fleet.ev_clusters
        )
        gap_kw = demand_kw - (gensets_kw + v2g_kw + packs_kw)
        if worst is None or gap_kw > worst[0]:
            worst = (gap_kw, demand_kw, v2g_kw, tick_time.hour)
    gap_kw, demand_kw, v2g_kw, hour = worst
    return (
        f"capacity gap (worst hour): essential T0D+T0+T1 {demand_kw:,.0f} kW at {hour:02d}:00 vs DER "
        f"{gensets_kw + v2g_kw + packs_kw:,.0f} kW (gensets {gensets_kw:,.0f} + V2G {v2g_kw:,.0f} "
        f"+ backup packs {packs_kw:,.0f}) -> gap {gap_kw:,.0f} kW"
    )


def run_preset(preset: PresetRun) -> dict[str, ScenarioResult]:
    n_ticks = len(preset.scenario.weather_series_c)
    print(
        f"\n=== {preset.name}: {preset.scenario.horizon_h:.0f} h, {n_ticks} ticks, "
        f"seed={preset.scenario.seed}, import cap "
        f"{preset.grid_import_cap_kw:,.0f} kW ==="
    )
    print(f"  {capacity_gap_line(preset)}")
    results: dict[str, ScenarioResult] = {}
    for name, controller in build_controllers(preset).items():
        result = make_stepper(preset).run(controller, n_ticks=n_ticks)
        results[name] = result
        print(f"\n  -- {name} --")
        _print_survival_table(result)
        _print_der_usage(result)
        _print_solve_stats(controller)
    return results


def _print_headline(preset_name: str, results: dict[str, ScenarioResult]) -> None:
    """The slide: T0-D/T0 survival hours per controller, and Lumen's delta over the best baseline."""
    baselines = {name: r for name, r in results.items() if name != LUMEN_CONTROLLER_NAME}
    lumen = results.get(LUMEN_CONTROLLER_NAME)
    print(f"\n  headline ({preset_name}) -- critical-tier survival hours")
    for tier in (Tier.T0D, Tier.T0, Tier.T1, Tier.T2):
        best_name, best = max(
            baselines.items(), key=lambda kv: kv[1].survival_hours_by_tier[tier]
        )
        line = (
            f"    {tier.value:>3}: best baseline {best.survival_hours_by_tier[tier]:6.2f} h "
            f"[strict {best.strict_survival_hours_by_tier[tier]:5.2f}] ({best_name})"
        )
        if lumen is not None:
            delta = lumen.survival_hours_by_tier[tier] - best.survival_hours_by_tier[tier]
            line += (
                f" -> lumen {lumen.survival_hours_by_tier[tier]:6.2f} h "
                f"[strict {lumen.strict_survival_hours_by_tier[tier]:5.2f}] ({delta:+.2f} h)"
            )
        print(line)


def main() -> None:
    for preset in build_presets():
        results = run_preset(preset)
        _print_headline(preset.name, results)


if __name__ == "__main__":
    main()
