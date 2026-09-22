"""The 15-minute tick loop: demand synthesis -> DER state -> controller decision -> dispatch.

`Stepper` owns every static scenario input (city, hazard timeline, weather, DER fleets) *and*
every tick's DER state evolution (genset fuel as an energy budget, EV/battery SoC integration from
controller setpoints, EV cold derate) -- controllers only emit intents via `Actions`. See
docs/ENGINE.md for the full state/forecast/actions/tick-order contract this module implements.
Dispatch itself, including the site-local vs coordinated islanding modes, is `engine/tick_dispatch.py`.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field, fields
from datetime import datetime, timedelta
from enum import Enum

from lumen_sim.data.synth_loads import cell_demand_kw, residential_demand_kw, site_demand_kw
from lumen_sim.domain import SHELTER_KINDS, Battery, City, EVCluster, FleetType, Genset, Site, Tier
from lumen_sim.engine.baselines import Controller
from lumen_sim.engine.charger_fleet import ChargerFleet
from lumen_sim.engine.clock import TICK_HOURS, TICK_MINUTES
from lumen_sim.engine.der_dynamics import (
    battery_runtime,
    ev_cluster_runtime,
    genset_runtime,
    v2g_pool_capacity_kwh,
)
from lumen_sim.engine.der_sources import genset_sources, storage_sources
from lumen_sim.engine.hazards import HazardEvent, energised_cells_at_tick
from lumen_sim.engine.import_cap import SHED_TOLERANCE_KW
from lumen_sim.engine.islands import compute_islands
from lumen_sim.engine.kpi import RunTotals, survival_hours
from lumen_sim.engine.records import TickRecord, build_tick_record
from lumen_sim.engine.site_local import RESIDENTIAL_HOST_PREFIX, HostLoad, residential_host_key
from lumen_sim.engine.state import Actions, DerState, ForecastWindow, SimState
from lumen_sim.engine.storage_ops import apply_charging, deplete_sources, with_autonomous_backup
from lumen_sim.engine.tick_dispatch import dispatch_tick
from lumen_sim.risk.signals import PrecursorSignal
from lumen_sim.risk.state_machine import RiskState, RiskStateMachine, degraded_mode

__all__ = ["TICK_HOURS", "ScenarioResult", "Stepper"]

FORECAST_HORIZON_TICKS = 4  # 1 hour lookahead
STORAGE_ETA_CHARGE = 0.95
STORAGE_ETA_DISCHARGE = 0.95


@dataclass(frozen=True)
class ScenarioResult:
    essential_served_kwh_by_tier: dict[Tier, float]
    essential_shed_kwh_by_tier: dict[Tier, float]
    comfort_served_kwh_by_tier: dict[Tier, float]
    comfort_shed_kwh_by_tier: dict[Tier, float]
    survival_hours_by_tier: dict[Tier, float]
    max_island_cell_count: int
    ticks_with_active_pooling: int
    ev_discharged_kwh_by_fleet_type: dict[FleetType, float]
    battery_discharged_kwh: float
    genset_fuel_kwh_used: float
    strict_survival_hours_by_tier: dict[Tier, float]  # first tick with *any* essential shortfall
    import_cap_shed_kwh: float  # load the Stepper shed because the controller over-imported
    ticks_import_cap_enforced: int
    produced_kwh_by_asset: dict[str, float] = field(default_factory=dict)  # energy delivered to load
    charged_kwh_by_asset: dict[str, float] = field(default_factory=dict)  # energy drawn from the grid
    fuel_kwh_used_by_genset: dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict:
        """JSON-safe: enum keys become their string values."""
        return {
            f.name: _plain(getattr(self, f.name)) for f in fields(self)
        }


def _charging_setpoints(
    setpoints_kw: dict[str, float], actions: Actions, import_cap_shed_kw: float
) -> dict[str, float]:
    """The setpoints charging may act on. With grid-connected DER on, a tick where the import cap is
    already shedding load charges nothing: a pack must not take grid power that load was denied
    (a charging draw is otherwise not counted against the cap, docs/ENGINE.md). Off, unchanged."""
    if not actions.grid_connected_der or import_cap_shed_kw <= SHED_TOLERANCE_KW:
        return setpoints_kw
    return {asset_id: kw for asset_id, kw in setpoints_kw.items() if kw <= 0}


def _plain(value):
    if isinstance(value, dict):
        return {(k.value if isinstance(k, Enum) else k): v for k, v in value.items()}
    return value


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
    # Battery ids that behave like a UPS (T0-D siren/ESTER packs, M4): they discharge into their own
    # cell whenever it is de-energised, without needing a controller setpoint. A controller that
    # does command one overrides the automatic behaviour.
    autonomous_backup_ids: frozenset[str] = frozenset()
    # Genset/battery id -> the site it is wired to, for site-local islanding. Private EV clusters
    # are hosted by their cell's residential load automatically (V2H); unmapped assets serve
    # nothing in site-local mode.
    asset_host_site_ids: dict[str, str] = field(default_factory=dict)
    charger_fleets: tuple[ChargerFleet, ...] = ()
    # S4 risk engine (docs/PLAN.md §6.3): a scenario's precursor signals, per tick, tied to its
    # hazard timeline (e.g. via `risk.state_machine.ramp_precursor`). Empty by default -- a
    # scenario with no precursors wired in behaves exactly as before S4.
    risk_signals_by_tick: dict[int, tuple[PrecursorSignal, ...]] = field(default_factory=dict)
    risk_hysteresis_ticks: int = 4

    def _sites_by_cell(self) -> dict[str, list[Site]]:
        by_cell: dict[str, list[Site]] = defaultdict(list)
        for site in self.city.sites:
            by_cell[site.cell_id].append(site)
        return by_cell

    def demand_by_cell(
        self,
        tick: int,
        sites_by_cell: dict[str, list[Site]],
        activated_shelter_ids: frozenset[str] | None = None,
    ):
        tick_time = self.start + timedelta(minutes=TICK_MINUTES * tick)
        temp_c = self.weather_by_tick[tick]
        shelters = self.activated_shelter_ids if activated_shelter_ids is None else activated_shelter_ids
        return {
            cell.id: cell_demand_kw(
                cell, sites_by_cell.get(cell.id, ()), tick_time, temp_c, self.city.id, shelters,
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

    def host_by_asset(self) -> dict[str, str]:
        hosts = dict(self.asset_host_site_ids)
        hosts.update({
            c.id: residential_host_key(c.cell_id)
            for c in self.ev_clusters
            if c.fleet_type is FleetType.private
        })
        return hosts

    def _host_loads(
        self, host_keys: frozenset[str], tick_time: datetime, temp_c: float
    ) -> dict[str, HostLoad]:
        sites_by_id = {s.id: s for s in self.city.sites}
        population = {c.id: c.population_estimate for c in self.city.cells}
        loads: dict[str, HostLoad] = {}
        for key in host_keys:
            if key.startswith(RESIDENTIAL_HOST_PREFIX):
                cell_id = key.removeprefix(RESIDENTIAL_HOST_PREFIX)
                demand = residential_demand_kw(population.get(cell_id, 0), tick_time, temp_c, self.city.id)
                loads[key] = HostLoad(cell_id, Tier.T3, demand)
            elif key in sites_by_id:
                site = sites_by_id[key]
                demand = site_demand_kw(site, tick_time, temp_c, self.city.id, self.activated_shelter_ids)
                loads[key] = HostLoad(site.cell_id, site.tier, demand)
        return loads

    def _der_state(self, hour, temp_c, fuel_kwh, energy_kwh, genset_on) -> DerState:
        return DerState(
            ev_clusters=tuple(
                ev_cluster_runtime(c, hour, temp_c, energy_kwh[c.id]) for c in self.ev_clusters
            ),
            gensets=tuple(
                genset_runtime(g, fuel_kwh[g.id], genset_on.get(g.id, False)) for g in self.gensets
            ),
            batteries=tuple(battery_runtime(b, energy_kwh[b.id]) for b in self.batteries),
        )

    def _charger_commands(
        self, produced: dict[str, float], charged: dict[str, float]
    ) -> tuple[ChargerFleet, ...]:
        """Each cluster's applied net kW (charge minus discharge), split across its chargers."""
        return tuple(
            fleet.commanded(charged.get(fleet.cluster_id, 0.0) - produced.get(fleet.cluster_id, 0.0))
            for fleet in self.charger_fleets
        )

    @staticmethod
    def _dynamic_shelter_activation(
        risk_state: RiskState | None, dark_cells: frozenset[str], shelter_ids_by_cell: dict[str, list[str]]
    ) -> frozenset[str]:
        """S4-fixes M4: once the risk engine reaches Readiness or Emergency, activate every
        shelter site (`Site.kind in domain.SHELTER_KINDS` -- S8 bug fix, Opus review HIGH #5: was
        `Site.kind == "shelter"`, which matches no real site) in a currently dark cell --
        `dark_cells` is this tick's hazard-de-energised set, known before the controller decides,
        so activation lags a controller-forced cut by at most one tick (documented
        approximation). `risk_state=None` (no risk engine wired) never activates dynamically,
        matching pre-S4 behaviour exactly."""
        if risk_state not in (RiskState.readiness, RiskState.emergency):
            return frozenset()
        return frozenset(
            site_id for cell_id in dark_cells for site_id in shelter_ids_by_cell.get(cell_id, ())
        )

    def _risk_scores(self, risk_machine: RiskStateMachine | None, tick: int) -> dict[str, float] | None:
        """Steps `risk_machine` for this tick and flattens the result into `TickRecord.risk`'s
        `dict[str, float]` shape: state ordinal, degraded-mode flag, and each active signal's
        severity ordinal keyed `signal:<id>`. `None` when no risk engine is wired (default)."""
        if risk_machine is None:
            return None
        signals = self.risk_signals_by_tick.get(tick, ())
        state = risk_machine.step(tick, signals)
        scores: dict[str, float] = {
            "state": float(list(RiskState).index(state)),
            "degraded_mode": 1.0 if degraded_mode(signals) else 0.0,
        }
        scores.update({f"signal:{s.id}": float(s.severity()) for s in signals})
        return scores

    def run(
        self,
        controller: Controller,
        n_ticks: int,
        on_tick: Callable[[TickRecord], None] | None = None,
    ) -> ScenarioResult:
        """Runs `n_ticks`; `on_tick`, if given, receives one `TickRecord` per tick (docs/ENGINE.md)."""
        sites_by_cell = self._sites_by_cell()
        all_cell_ids = frozenset(c.id for c in self.city.cells)
        edges = self.city.edges
        host_by_asset = self.host_by_asset()
        host_keys = frozenset(host_by_asset.values())
        fleet_type_by_cluster = {c.id: c.fleet_type for c in self.ev_clusters}
        cell_district_id = {c.id: c.district_id for c in self.city.cells}
        capacity_kwh = {c.id: v2g_pool_capacity_kwh(c) for c in self.ev_clusters}
        capacity_kwh.update({b.id: b.capacity_kwh for b in self.batteries})

        fuel_kwh = {g.id: g.kw * g.fuel_hours for g in self.gensets}
        energy_kwh = {c.id: capacity_kwh[c.id] * c.soc_mean for c in self.ev_clusters}
        energy_kwh.update({b.id: b.capacity_kwh * b.soc for b in self.batteries})
        previous_genset_on: dict[str, bool] = {}
        totals = RunTotals.empty()
        risk_machine = (
            RiskStateMachine(hysteresis_ticks=self.risk_hysteresis_ticks)
            if self.risk_signals_by_tick else None
        )
        shelter_ids_by_cell: dict[str, list[str]] = defaultdict(list)
        for site in self.city.sites:
            if site.kind in SHELTER_KINDS:
                shelter_ids_by_cell[site.cell_id].append(site.id)

        for tick in range(n_ticks):
            tick_time = self.start + timedelta(minutes=TICK_MINUTES * tick)
            temp_c = self.weather_by_tick[tick]
            hazard_energised = energised_cells_at_tick(tick, all_cell_ids, self.hazard_events)
            active_shelters = self.activated_shelter_ids | self._dynamic_shelter_activation(
                risk_machine.state if risk_machine is not None else None,
                all_cell_ids - hazard_energised, shelter_ids_by_cell,
            )
            demand = self.demand_by_cell(tick, sites_by_cell, active_shelters)

            der = self._der_state(tick_time.hour, temp_c, fuel_kwh, energy_kwh, previous_genset_on)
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
            actions = controller.decide(state, self._forecast(tick, n_ticks, sites_by_cell))
            previous_genset_on = dict(actions.genset_on)

            dispatch_gensets = tuple(
                genset_runtime(g, fuel_kwh[g.id], actions.genset_on.get(g.id, False))
                for g in self.gensets
            )
            dark_cells = (all_cell_ids - hazard_energised) | (
                frozenset() if actions.tier_exempt else actions.forced_off_cells
            )
            setpoints = with_autonomous_backup(
                actions.der_setpoints_kw, der.batteries, self.autonomous_backup_ids, dark_cells
            )
            sources = genset_sources(dispatch_gensets, actions.genset_level_kw) + storage_sources(
                der.ev_clusters, der.batteries, setpoints, STORAGE_ETA_DISCHARGE
            )
            site_local = actions.islanding_mode == "site_local"
            # grid-connected DER needs each genset's host-site demand too (tick_dispatch, S9)
            needs_hosts = site_local or actions.grid_connected_der
            dispatch = dispatch_tick(
                all_cell_ids=all_cell_ids, edges=edges, damaged_edges=self.damaged_edges,
                demand_by_cell=demand, hazard_energised=hazard_energised, actions=actions,
                sources=sources,
                host_loads=self._host_loads(host_keys, tick_time, temp_c) if needs_hosts else {},
                host_by_asset=host_by_asset, grid_import_cap_kw=self.grid_import_cap_kw, tick=tick,
            )
            if dispatch.import_cap_shed_kw > 0:
                totals.import_cap_shed_kwh += dispatch.import_cap_shed_kw * TICK_HOURS
                totals.ticks_import_cap_enforced += 1
            island_size = max((len(island.dark) for island in dispatch.islands), default=0)
            totals.max_island_cell_count = max(totals.max_island_cell_count, island_size)
            if island_size >= 2:
                totals.ticks_with_active_pooling += 1

            deplete_sources(
                dispatch.produced_by_asset, sources, fuel_kwh, energy_kwh, fleet_type_by_cluster, totals
            )
            charging = _charging_setpoints(setpoints, actions, dispatch.import_cap_shed_kw)
            charged_kw = apply_charging(
                charging, der, all_cell_ids - dark_cells, energy_kwh, capacity_kwh,
                STORAGE_ETA_CHARGE, totals,
            )
            totals.accumulate(dispatch.results, tick)

            if on_tick is not None:
                on_tick(build_tick_record(
                    tick=tick, timestamp=tick_time, temperature_c=temp_c,
                    energised_cells=hazard_energised, damaged_edges=self.damaged_edges,
                    islands=dispatch.islands, cell_district_id=cell_district_id,
                    results=dispatch.results, actions=actions,
                    ev_clusters=self.ev_clusters, batteries=self.batteries, gensets=self.gensets,
                    genset_on={g.id: g.on for g in dispatch_gensets}, setpoints_kw=setpoints,
                    energy_kwh_by_storage_id=energy_kwh, fuel_kwh_by_genset_id=fuel_kwh,
                    produced_by_asset=dispatch.produced_by_asset, charged_kw_by_asset=charged_kw,
                    charger_fleets=self._charger_commands(dispatch.produced_by_asset, charged_kw),
                    import_cap_shed_kw=dispatch.import_cap_shed_kw,
                    risk=self._risk_scores(risk_machine, tick),
                    activated_shelter_ids=active_shelters,
                    sources=sources,
                ))

        return ScenarioResult(
            essential_served_kwh_by_tier=totals.essential_served,
            essential_shed_kwh_by_tier=totals.essential_shed,
            comfort_served_kwh_by_tier=totals.comfort_served,
            comfort_shed_kwh_by_tier=totals.comfort_shed,
            survival_hours_by_tier=survival_hours(totals.first_material_shed_tick, n_ticks),
            max_island_cell_count=totals.max_island_cell_count,
            ticks_with_active_pooling=totals.ticks_with_active_pooling,
            ev_discharged_kwh_by_fleet_type=totals.ev_discharged_kwh,
            battery_discharged_kwh=totals.battery_discharged_kwh,
            genset_fuel_kwh_used=totals.genset_fuel_kwh_used,
            strict_survival_hours_by_tier=survival_hours(totals.first_any_shed_tick, n_ticks),
            import_cap_shed_kwh=totals.import_cap_shed_kwh,
            ticks_import_cap_enforced=totals.ticks_import_cap_enforced,
            produced_kwh_by_asset=totals.produced_kwh_by_asset,
            charged_kwh_by_asset=totals.charged_kwh_by_asset,
            fuel_kwh_used_by_genset=totals.fuel_kwh_used_by_genset,
        )
