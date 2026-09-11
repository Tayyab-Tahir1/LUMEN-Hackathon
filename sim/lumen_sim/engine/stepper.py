"""The 15-minute tick loop: demand synthesis -> DER state -> controller decision -> dispatch.

`Stepper` owns every static scenario input (city, hazard timeline, weather, DER fleets) *and*
every tick's DER state evolution (genset fuel as an energy budget, EV cold derate) -- controllers
only emit intents via `Actions`. See docs/ENGINE.md for the full state/forecast/actions/tick-order
contract this module implements (S2-fixes H1/C1/H3/H4).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta

from lumen_sim.data.synth_loads import TierDemand, cell_demand_kw
from lumen_sim.domain import Battery, City, EVCluster, FeederEdge, Genset, Site, Tier
from lumen_sim.engine.baselines import Controller
from lumen_sim.engine.clock import TICK_HOURS, TICK_MINUTES
from lumen_sim.engine.der_dynamics import battery_runtime, ev_cluster_runtime, genset_runtime
from lumen_sim.engine.dispatch import CellDispatchResult, allocate_cell, allocate_cell_partial_grid
from lumen_sim.engine.hazards import HazardEvent, energised_cells_at_tick
from lumen_sim.engine.islands import allocate_island, compute_islands, spanning_tree_edges
from lumen_sim.engine.scheduler import EXEMPT_TIERS
from lumen_sim.engine.state import Actions, DerState, ForecastWindow, GensetRuntime, SimState

FORECAST_HORIZON_TICKS = 4  # 1 hour lookahead


@dataclass(frozen=True)
class ScenarioResult:
    essential_served_kwh_by_tier: dict[Tier, float]
    essential_shed_kwh_by_tier: dict[Tier, float]
    comfort_served_kwh_by_tier: dict[Tier, float]
    comfort_shed_kwh_by_tier: dict[Tier, float]
    survival_hours_by_tier: dict[Tier, float]
    max_island_cell_count: int
    ticks_with_active_pooling: int


def _genset_capacity_by_cell(gensets: tuple[GensetRuntime, ...]) -> dict[str, float]:
    """Sums the rated kW of every currently-`on` genset, per cell."""
    by_cell: dict[str, float] = defaultdict(float)
    for genset in gensets:
        if genset.on:
            by_cell[genset.cell_id] += genset.kw
    return dict(by_cell)


def _attribute_production_to_gensets(
    produced_kw_by_cell: dict[str, float], gensets: tuple[GensetRuntime, ...]
) -> dict[str, float]:
    """Splits each cell's total DER production across its `on` gensets, proportional to rated kW
    (a cell hosting several gensets has no per-genset dispatch signal -- see docs/ENGINE.md)."""
    on_by_cell: dict[str, list[GensetRuntime]] = defaultdict(list)
    for genset in gensets:
        if genset.on:
            on_by_cell[genset.cell_id].append(genset)

    produced: dict[str, float] = {}
    for cell_id, total_kw in produced_kw_by_cell.items():
        cell_gensets = on_by_cell.get(cell_id, ())
        rated_total = sum(g.kw for g in cell_gensets)
        if rated_total <= 0:
            continue
        for genset in cell_gensets:
            produced[genset.id] = total_kw * (genset.kw / rated_total)
    return produced


@dataclass(frozen=True)
class Stepper:
    city: City
    hazard_events: tuple[HazardEvent, ...]
    weather_by_tick: tuple[float, ...]
    start: datetime
    activated_shelter_ids: frozenset[str] = frozenset()
    gensets: tuple[Genset, ...] = ()
    ev_clusters: tuple[EVCluster, ...] = ()
    batteries: tuple[Battery, ...] = ()
    grid_import_cap_kw: float | None = None
    damaged_edges: frozenset[frozenset[str]] = frozenset()

    def _sites_by_cell(self) -> dict[str, list[Site]]:
        by_cell: dict[str, list[Site]] = defaultdict(list)
        for site in self.city.sites:
            by_cell[site.cell_id].append(site)
        return by_cell

    def demand_by_cell(self, tick: int, sites_by_cell: dict[str, list[Site]]):
        tick_time = self.start + timedelta(minutes=TICK_MINUTES * tick)
        temp_c = self.weather_by_tick[tick]
        return {
            cell.id: cell_demand_kw(
                cell, sites_by_cell.get(cell.id, ()), tick_time, temp_c, self.city.id,
                self.activated_shelter_ids,
            )
            for cell in self.city.cells
        }

    def _forecast(self, tick: int, n_ticks: int, sites_by_cell: dict[str, list[Site]]) -> ForecastWindow:
        horizon = max(0, min(FORECAST_HORIZON_TICKS, n_ticks - tick - 1))
        future_ticks = tuple(tick + 1 + i for i in range(horizon))
        return ForecastWindow(
            ticks=future_ticks,
            demand_by_cell=tuple(self.demand_by_cell(t, sites_by_cell) for t in future_ticks),
            temperature_c=tuple(self.weather_by_tick[t] for t in future_ticks),
            grid_import_cap_kw=tuple(self.grid_import_cap_kw for _ in future_ticks),
        )

    def _dispatch_tick(
        self,
        all_cell_ids: frozenset[str],
        edges: tuple[FeederEdge, ...],
        demand_by_cell: dict[str, dict[Tier, TierDemand]],
        hazard_energised: frozenset[str],
        actions: Actions,
        gensets: tuple[GensetRuntime, ...],
    ) -> tuple[dict[str, CellDispatchResult], dict[str, float], int]:
        """Returns (per-cell results, per-genset kW produced this tick, this tick's max island
        size) -- H4's restoration ordering is a black-start *sequencing* concern (which cells the
        hazard curve brings back first, already tier-priority-ordered -- see `RestorationCurve`
        STAGED in hazards.py) rather than a per-tick dispatch concern, so it does not appear here.
        """
        hazard_down = all_cell_ids - hazard_energised
        if actions.tier_exempt:
            non_exempt_forced_off: frozenset[str] = frozenset()
            tier_exempt_cells = actions.forced_off_cells - hazard_down
        else:
            non_exempt_forced_off = actions.forced_off_cells
            tier_exempt_cells = frozenset()
        fully_down_cells = hazard_down | non_exempt_forced_off

        genset_capacity_by_cell = _genset_capacity_by_cell(gensets)
        results: dict[str, CellDispatchResult] = {}
        produced_kw_by_cell: dict[str, float] = {}

        for cell_id, demand in demand_by_cell.items():
            if cell_id in fully_down_cells or cell_id in tier_exempt_cells:
                continue
            results[cell_id] = allocate_cell(demand, grid_available=True, der_capacity_kw=0.0)

        for cell_id in tier_exempt_cells:
            der_kw = genset_capacity_by_cell.get(cell_id, 0.0)
            results[cell_id] = allocate_cell_partial_grid(
                demand_by_cell[cell_id], EXEMPT_TIERS, der_capacity_kw=der_kw
            )
            produced_kw_by_cell[cell_id] = results[cell_id].der_kw

        max_island_size = 0
        islands = compute_islands(all_cell_ids, edges, all_cell_ids - fully_down_cells, self.damaged_edges)
        for island in islands:
            cells = sorted(island)
            max_island_size = max(max_island_size, len(cells))
            tree_edges = spanning_tree_edges(cells, edges)
            der_capacity = {cid: genset_capacity_by_cell.get(cid, 0.0) for cid in cells}
            island_result = allocate_island(cells, demand_by_cell, der_capacity, tree_edges)
            results.update(island_result.cell_results)
            for cell_id, produced in island_result.der_produced_by_cell.items():
                produced_kw_by_cell[cell_id] = produced_kw_by_cell.get(cell_id, 0.0) + produced

        produced_by_genset = _attribute_production_to_gensets(produced_kw_by_cell, gensets)
        return results, produced_by_genset, max_island_size

    def run(self, controller: Controller, n_ticks: int) -> ScenarioResult:
        sites_by_cell = self._sites_by_cell()
        all_cell_ids = frozenset(c.id for c in self.city.cells)
        edges = self.city.edges

        fuel_kwh_by_genset_id = {g.id: g.kw * g.fuel_hours for g in self.gensets}
        previous_genset_on: dict[str, bool] = {}

        essential_served_kwh_by_tier: dict[Tier, float] = dict.fromkeys(Tier, 0.0)
        essential_shed_kwh_by_tier: dict[Tier, float] = dict.fromkeys(Tier, 0.0)
        comfort_served_kwh_by_tier: dict[Tier, float] = dict.fromkeys(Tier, 0.0)
        comfort_shed_kwh_by_tier: dict[Tier, float] = dict.fromkeys(Tier, 0.0)
        first_essential_shed_tick_by_tier: dict[Tier, int | None] = dict.fromkeys(Tier, None)
        max_island_cell_count = 0
        ticks_with_active_pooling = 0

        for tick in range(n_ticks):
            tick_time = self.start + timedelta(minutes=TICK_MINUTES * tick)
            temp_c = self.weather_by_tick[tick]
            demand = self.demand_by_cell(tick, sites_by_cell)
            hazard_energised = energised_cells_at_tick(tick, all_cell_ids, self.hazard_events)

            state_gensets = tuple(
                genset_runtime(g, fuel_kwh_by_genset_id[g.id], previous_genset_on.get(g.id, False))
                for g in self.gensets
            )
            der = DerState(
                ev_clusters=tuple(
                    ev_cluster_runtime(c, tick_time.hour, temp_c) for c in self.ev_clusters
                ),
                gensets=state_gensets,
                batteries=tuple(battery_runtime(b) for b in self.batteries),
            )
            state = SimState(
                tick=tick,
                energised_cells=hazard_energised,
                damaged_edges=self.damaged_edges,
                islands=compute_islands(all_cell_ids, edges, hazard_energised, self.damaged_edges),
                demand_by_cell=demand,
                der=der,
                grid_import_cap_kw=self.grid_import_cap_kw,
                weather_now_c=temp_c,
            )
            forecast = self._forecast(tick, n_ticks, sites_by_cell)
            actions = controller.decide(state, forecast)
            previous_genset_on = dict(actions.genset_on)

            dispatch_gensets = tuple(
                genset_runtime(g, fuel_kwh_by_genset_id[g.id], actions.genset_on.get(g.id, False))
                for g in self.gensets
            )
            results, produced_by_genset, island_size = self._dispatch_tick(
                all_cell_ids, edges, demand, hazard_energised, actions, dispatch_gensets
            )
            max_island_cell_count = max(max_island_cell_count, island_size)
            if island_size >= 2:
                ticks_with_active_pooling += 1
            for genset_id, produced_kw in produced_by_genset.items():
                fuel_kwh_by_genset_id[genset_id] = max(
                    0.0, fuel_kwh_by_genset_id[genset_id] - produced_kw * TICK_HOURS
                )

            for result in results.values():
                for tier in Tier:
                    disp = result.dispatch_by_tier[tier]
                    essential_served_kwh_by_tier[tier] += disp.essential_served_kw * TICK_HOURS
                    essential_shed_kwh_by_tier[tier] += disp.essential_shed_kw * TICK_HOURS
                    comfort_served_kwh_by_tier[tier] += disp.comfort_served_kw * TICK_HOURS
                    comfort_shed_kwh_by_tier[tier] += disp.comfort_shed_kw * TICK_HOURS
                    if disp.essential_shed_kw > 1e-9 and first_essential_shed_tick_by_tier[tier] is None:
                        first_essential_shed_tick_by_tier[tier] = tick

        survival_hours_by_tier = {
            tier: (
                first_essential_shed_tick_by_tier[tier] * TICK_HOURS
                if first_essential_shed_tick_by_tier[tier] is not None
                else n_ticks * TICK_HOURS
            )
            for tier in Tier
        }
        return ScenarioResult(
            essential_served_kwh_by_tier,
            essential_shed_kwh_by_tier,
            comfort_served_kwh_by_tier,
            comfort_shed_kwh_by_tier,
            survival_hours_by_tier,
            max_island_cell_count,
            ticks_with_active_pooling,
        )
