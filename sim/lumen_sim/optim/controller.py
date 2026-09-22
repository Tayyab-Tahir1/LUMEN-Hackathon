"""`MilpController`: the engine's `Controller` protocol backed by the rolling-horizon MILP.

Each tick it projects `SimState` + `ForecastWindow` into an `OptimProblem` over the next `H` native
ticks, solves it with HiGHS under a time limit, and applies **only the first tick** of the schedule
-- the receding-horizon pattern of Palma-Behnke et al. that the LP-EMS paper also uses. The next
tick warm-starts from this tick's solution, and a failed or timed-out solve falls back to
`HeuristicFallback` with the reason logged.

The horizon is non-uniform: `fine_ticks` at the native 15-minute resolution followed by coarser
intervals of `coarse_tick_span` ticks each. Only the first tick is ever applied, so the tail only
has to shape that decision (chiefly: how much genset fuel and pack energy to keep in reserve), and
coarsening it is what keeps a 24-hour lookahead inside the 2-second solve budget. See docs/MODEL.md.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta

from lumen_sim.data.synth_loads import TierDemand, site_demand_kw
from lumen_sim.domain import PV, Battery, City, EVCluster, Genset, Site, Tier
from lumen_sim.engine.baselines import Controller
from lumen_sim.engine.clock import TICK_HOURS, TICK_MINUTES, TICKS_PER_HOUR
from lumen_sim.engine.der_dynamics import v2g_pool_capacity_kwh
from lumen_sim.engine.hub_assignment import extra_hub_ev_clusters
from lumen_sim.engine.state import Actions, ForecastWindow, SimState
from lumen_sim.ml import forecast as ml_forecast
from lumen_sim.ml import loader as ml_loader
from lumen_sim.optim.aggregation import battery_storage_specs, ev_cluster_storage_specs
from lumen_sim.optim.heuristic import HeuristicFallback
from lumen_sim.optim.model import solve_dispatch
from lumen_sim.optim.problem import (
    EdgeSpec,
    GensetSpec,
    LoadSpec,
    ObjectiveWeights,
    OptimProblem,
    OptimSolution,
    PVSpec,
    StorageSpec,
)
from lumen_sim.optim.solver import shift_warm_start

logger = logging.getLogger(__name__)

# Tiers whose essential load a dark cell's own DER must always be commanded to carry, whatever the
# optimiser planned -- see `_critical_floor_kw`.
CRITICAL_TIERS: frozenset[Tier] = frozenset({Tier.T0D, Tier.T0, Tier.T1})
_ZERO_DEMAND = TierDemand(0.0, 0.0)


@dataclass
class _Horizon:
    """The projected lookahead: one entry per model tick, native ticks folded into the tail."""

    tick_hours: tuple[float, ...]
    demand: tuple[dict[str, dict[Tier, TierDemand]], ...]
    temperature_c: tuple[float, ...]
    import_cap_kw: tuple[float | None, ...]
    clock_hours: tuple[int, ...]
    timestamps: tuple[datetime, ...] = ()

    def __len__(self) -> int:
        return len(self.tick_hours)


@dataclass
class MilpController:
    """Rolling-horizon MILP dispatch. Stateful only in its solver cache and solve statistics --
    it never mutates `SimState`."""

    city: City
    gensets: tuple[Genset, ...] = ()
    ev_clusters: tuple[EVCluster, ...] = ()
    batteries: tuple[Battery, ...] = ()
    pvs: tuple[PV, ...] = ()
    start: datetime | None = None
    horizon_ticks: int = 4 * TICKS_PER_HOUR * 6  # 24 h of native 15-minute ticks
    fine_ticks: int = 8  # leading ticks kept at native resolution (2 h)
    coarse_tick_span: int = 8  # native ticks folded into one tail interval (2 h)
    binary_ticks: int = 8
    time_limit_s: float = 2.0
    mip_gap: float = 0.01
    weights: ObjectiveWeights = field(default_factory=ObjectiveWeights)
    fallback: Controller = field(default_factory=HeuristicFallback)
    warm_start_enabled: bool = True
    # S7 fix round 1 item 1: opt-in gate for the ML demand/PV hooks below -- off by default so
    # every KPI this project has quoted stays reproducible whether or not `sim/models/` exists.
    # `scenarios/assets.py.build_milp_controller` leaves this off; `api/runs.py._execute` (S7 fix
    # round 2 item 1) flips it on for a run's `MilpController` when the process has
    # `LUMEN_ML_FORECAST=1` set, for a demo run that specifically wants to show the ML track live.
    use_ml_forecast: bool = False
    # S8 (docs/API.md "Mobile hub assignment"): opt-in gate for the mobile-hub-volunteer MILP hook
    # -- off by default until a regression run shows it doesn't change any committed KPI.
    # `scenarios/assets.py.build_milp_controller` leaves this off; nothing flips it on today (a
    # future demo/API opt-in, mirroring `use_ml_forecast`'s `LUMEN_ML_FORECAST` pattern).
    use_hub_volunteers: bool = False
    # S9 (docs/MODEL.md §4.3a): opt-in gate for grid-connected DER -- off by default, like the two
    # flags above. On, the emitted `Actions` ask the Stepper to let DER in energised cells relieve the
    # import cap, and each genset is bounded to its host site's demand while its cell is energised.
    # `genset_host_site_ids` (genset id -> site id) supplies those hosts; a genset without one may
    # not run grid-parallel at all. `scenarios/assets.py.build_milp_controller` turns it on for the
    # interconnector presets only.
    grid_connected_der: bool = False
    genset_host_site_ids: dict[str, str] = field(default_factory=dict)
    # Native tick at which the grid is forecast to return (an operator's ETR). When the outage runs
    # past the horizon, each window may burn only its pro-rata share of the remaining fuel (M5).
    restoration_tick: int | None = None
    solve_seconds: list[float] = field(default_factory=list)
    search_seconds: list[float] = field(default_factory=list)
    fallback_count: int = 0
    _warm_start: dict[str, float] = field(default_factory=dict, repr=False)
    _site_by_id: dict[str, Site] = field(default_factory=dict, init=False, repr=False)

    def __post_init__(self) -> None:
        if self.use_hub_volunteers:
            self.ev_clusters = self.ev_clusters + extra_hub_ev_clusters(self.city)

    # --- Controller protocol -------------------------------------------------------------------

    def decide(self, state: SimState, forecast: ForecastWindow) -> Actions:
        if self.time_limit_s <= 0:
            # No solver budget at all: a controller with nothing to spend must not start a solve
            # it cannot finish. This is also the configuration the fallback test exercises.
            return self._fall_back(state, forecast, "no solve budget")
        problem = self.build_problem(state, forecast)
        solution = solve_dispatch(
            problem,
            time_limit_s=self.time_limit_s,
            mip_gap=self.mip_gap,
            warm_start=shift_warm_start(self._warm_start, self.fine_ticks)
            if self.warm_start_enabled else None,
            collect_warm_start=self.warm_start_enabled,
        )
        self.solve_seconds.append(solution.solve_seconds)
        self.search_seconds.append(solution.search_seconds)
        if not solution.is_usable:
            return self._fall_back(state, forecast, solution.status)
        if self.warm_start_enabled:
            self._warm_start = solution.warm_start
        return self._actions_from(solution, problem, state)

    def _fall_back(self, state: SimState, forecast: ForecastWindow, reason: str) -> Actions:
        self.fallback_count += 1
        logger.warning(
            "tick %d: MILP returned %s within %.2fs -- heuristic fallback engaged",
            state.tick, reason, self.time_limit_s,
        )
        actions = self.fallback.decide(state, forecast)
        # the fallback's own islanding mode stands: without a plan there is no coordinated islanding
        return replace(actions, alerts=actions.alerts + (("solver_fallback", reason),))

    # --- state -> problem ----------------------------------------------------------------------

    def horizon_tick_hours(self) -> tuple[float, ...]:
        """Interval lengths of the model's ticks: `fine_ticks` native ones, then coarse blocks."""
        fine = min(self.fine_ticks, self.horizon_ticks)
        lengths = [TICK_HOURS] * fine
        remaining = self.horizon_ticks - fine
        while remaining > 0:
            span = min(self.coarse_tick_span, remaining)
            lengths.append(span * TICK_HOURS)
            remaining -= span
        return tuple(lengths)

    def _project(self, state: SimState, forecast: ForecastWindow) -> _Horizon:
        """Persistence forecast beyond the engine's one-hour lookahead.

        `ForecastWindow` carries at most four ticks (docs/ENGINE.md); past that the last known
        demand, temperature and import cap are held constant, and the hazard's energisation pattern
        is held at today's -- assuming the blackout persists is the conservative choice for a
        controller deciding how much fuel and pack energy to hold back.
        """
        tick_hours = self.horizon_tick_hours()
        known_demand = (state.demand_by_cell, *forecast.demand_by_cell)
        known_temp = (state.weather_now_c, *forecast.temperature_c)
        known_cap = (state.grid_import_cap_kw, *forecast.grid_import_cap_kw)

        demand, temperature, caps, clock_hours, timestamps = [], [], [], [], []
        native_offset = 0
        for index, hours in enumerate(tick_hours):
            source = min(index, len(known_demand) - 1)
            demand.append(known_demand[source])
            temperature.append(known_temp[min(index, len(known_temp) - 1)])
            caps.append(known_cap[min(index, len(known_cap) - 1)])
            clock_hours.append(self._clock_hour(state.tick + native_offset))
            if self.start is not None:
                timestamps.append(self.start + timedelta(minutes=TICK_MINUTES * (state.tick + native_offset)))
            native_offset += round(hours / TICK_HOURS)
        demand = self._apply_ml_demand_growth(demand, len(known_demand), timestamps)
        return _Horizon(
            tick_hours, tuple(demand), tuple(temperature), tuple(caps), tuple(clock_hours), tuple(timestamps)
        )

    # A pickled-in growth ratio this far from 1.0 is almost certainly a bad forecast (a stale or
    # miscalibrated artifact), not a real demand swing -- clamped rather than trusted outright
    # (S7 fix round 1, item 2: an unclamped ratio let one bad tick roughly double or halve the
    # MILP's demand projection with no test catching it).
    _ML_DEMAND_RATIO_BOUNDS = (0.5, 1.5)

    def _apply_ml_demand_growth(
        self,
        demand: list[dict[str, dict[Tier, TierDemand]]],
        n_known: int,
        timestamps: list[datetime],
    ) -> list[dict[str, dict[Tier, TierDemand]]]:
        """Scales `_project`'s held/persisted tail (beyond `ForecastWindow`'s native lookahead) by
        the S7 demand forecaster's p50 growth ratio instead of flat persistence -- **opt-in**
        (`self.use_ml_forecast`, default `False`): S7 fix round 1 item 1 found this silently
        changed every quoted KPI (T0 survival 2.75 h vs 2.25 h) whenever `demand_lgbm.pkl` merely
        existed on disk, with no test on either side. With the flag off, artifact absent, no
        `start` anchor, or a degenerate/non-positive band this is a no-op, byte-identical to plain
        persistence. `CRITICAL_TIERS`' `essential_kw` (the life-safety floor) is never scaled --
        only `comfort_kw` moves for those tiers (item 10); other tiers scale both."""
        anchor_index = n_known - 1
        if (
            not self.use_ml_forecast
            or ml_loader.load_demand() is None
            or anchor_index < 0
            or len(timestamps) <= anchor_index
        ):
            return demand
        anchor_time = timestamps[anchor_index]
        horizon_h = max(1, round((timestamps[-1] - anchor_time).total_seconds() / 3600) + 1)
        band = ml_forecast.demand_band(anchor_time, horizon_h=horizon_h)
        anchor_mw = band.p50_mw[0]
        if anchor_mw <= 0 or min(band.p50_mw) <= 0:
            return demand
        lo, hi = self._ML_DEMAND_RATIO_BOUNDS
        scaled = list(demand)
        for index in range(anchor_index + 1, len(demand)):
            hours_ahead = max(0, round((timestamps[index] - anchor_time).total_seconds() / 3600))
            raw_ratio = band.p50_mw[min(hours_ahead, len(band.p50_mw) - 1)] / anchor_mw
            ratio = min(max(raw_ratio, lo), hi)
            scaled[index] = {
                cell_id: {
                    tier: (
                        TierDemand(td.essential_kw, td.comfort_kw * ratio)
                        if tier in CRITICAL_TIERS
                        else TierDemand(td.essential_kw * ratio, td.comfort_kw * ratio)
                    )
                    for tier, td in tiers.items()
                }
                for cell_id, tiers in demand[index].items()
            }
        return scaled

    def _clock_hour(self, native_tick: int) -> int:
        if self.start is None:
            return 0
        return (self.start + timedelta(minutes=TICK_MINUTES * native_tick)).hour

    def build_problem(self, state: SimState, forecast: ForecastWindow) -> OptimProblem:
        """Projects one tick's state into the MILP. Public so docs/MODEL.md's benchmark can time
        model build and solve separately."""
        horizon = self._project(state, forecast)
        n_ticks = len(horizon)
        cells = tuple(sorted(state.demand_by_cell))
        return OptimProblem(
            cells=cells,
            n_ticks=n_ticks,
            loads=_loads(cells, horizon.demand),
            storages=self._storages(state, horizon),
            gensets=tuple(
                GensetSpec(
                    id=genset.id, cell_id=genset.cell_id, kw=genset.kw,
                    min_load_frac=genset.min_load_frac,
                    fuel_kwh=genset.fuel_kwh * self._fuel_window_fraction(state),
                    grid_parallel_max_kw=self._grid_parallel_max_kw(genset.id, state, n_ticks),
                )
                for genset in state.der.gensets
            ),
            pvs=tuple(
                PVSpec(id=pv.id, cell_id=pv.cell_id, forecast_kw=self._pv_forecast_kw(pv, horizon))
                for pv in self.pvs
            ),
            edges=tuple(
                EdgeSpec(
                    a=edge.a, b=edge.b, cap_kw=edge.cap_kw,
                    usable=(frozenset({edge.a, edge.b}) not in state.damaged_edges,) * n_ticks,
                )
                for edge in self.city.edges
            ),
            energised=(state.energised_cells,) * n_ticks,
            grid_import_cap_kw=horizon.import_cap_kw,
            weights=self.weights,
            tick_hours=horizon.tick_hours,
            binary_ticks=self.binary_ticks,
        )

    def _grid_parallel_max_kw(
        self, genset_id: str, state: SimState, n_ticks: int
    ) -> tuple[float, ...] | None:
        """The genset's host-site demand now, held over the horizon (the same persistence as the
        rest of the projection); `None` when the flag is off, which leaves the model unchanged.
        Dynamically activated shelters are not visible here, so a shelter host counts as unoccupied
        in the plan -- the Stepper bounds by the real host load."""
        if not self.grid_connected_der:
            return None
        if not self._site_by_id:  # built once, on first use: only the flag-on path needs it
            self._site_by_id = {site.id: site for site in self.city.sites}
        site = self._site_by_id.get(self.genset_host_site_ids.get(genset_id, ""))
        if self.start is None:
            logger.warning(
                "grid_connected_der is on but the controller has no start time; genset %s may not "
                "run grid-parallel (its host-site demand cannot be computed)", genset_id,
            )
            return (0.0,) * n_ticks
        if site is None:
            return (0.0,) * n_ticks
        tick_time = self.start + timedelta(minutes=TICK_MINUTES * state.tick)
        demand = site_demand_kw(site, tick_time, state.weather_now_c, self.city.id)
        return (demand.essential_kw + demand.comfort_kw,) * n_ticks

    def _fuel_window_fraction(self, state: SimState) -> float:
        """Share of remaining fuel this window may plan to burn: horizon / remaining outage, when a
        restoration forecast says the outage outlasts the horizon, else all of it."""
        if self.restoration_tick is None:
            return 1.0
        horizon_h = sum(self.horizon_tick_hours())
        remaining_h = (self.restoration_tick - state.tick) * TICK_HOURS
        return 1.0 if remaining_h <= horizon_h else horizon_h / remaining_h

    def _storages(self, state: SimState, horizon: _Horizon) -> tuple[StorageSpec, ...]:
        capacity_by_cluster = {c.id: v2g_pool_capacity_kwh(c) for c in self.ev_clusters}
        energy_by_cluster = {
            runtime.id: capacity_by_cluster.get(runtime.id, 0.0) * runtime.soc_mean
            for runtime in state.der.ev_clusters
        }
        energy_by_battery = {
            runtime.id: runtime.capacity_kwh * runtime.soc for runtime in state.der.batteries
        }
        clusters = tuple(c for c in self.ev_clusters if c.id in energy_by_cluster)
        batteries = tuple(b for b in self.batteries if b.id in energy_by_battery)
        return ev_cluster_storage_specs(
            clusters, energy_by_cluster, start_hour=horizon.clock_hours[0],
            temps_c=horizon.temperature_c, hours=horizon.clock_hours,
        ) + battery_storage_specs(batteries, energy_by_battery, n_ticks=len(horizon))

    def _pv_forecast_kw(self, pv: PV, horizon: _Horizon) -> tuple[float, ...]:
        """The Tallinn snapshot has no PV assets yet (`self.pvs` is empty until S8), so this stays
        practically dead code today -- the variable and its curtailment output exist so adding a
        PV asset is a data change, not a code change. When a PV *is* configured and
        `self.use_ml_forecast` is set, it uses the S7 PV forecaster (`ml.forecast.pv_kw_per_kwp`)
        if `sim/models/pv_lgbm.pkl` is loaded and a `start` anchor is set; otherwise (including the
        flag off, S7 fix round 1 item 1's opt-in gate) it falls back to zero production, same as
        before S7."""
        n_ticks = len(horizon)
        if not self.use_ml_forecast or ml_loader.load_pv() is None or not horizon.timestamps:
            return (0.0,) * n_ticks
        anchor = horizon.timestamps[0]
        horizon_h = max(1, round((horizon.timestamps[-1] - anchor).total_seconds() / 3600) + 1)
        kw_per_kwp = ml_forecast.pv_kw_per_kwp(anchor, horizon_h=horizon_h)
        result = []
        for ts in horizon.timestamps:
            hours_ahead = max(0, round((ts - anchor).total_seconds() / 3600))
            # `PV.capacity_kw` is treated as a kWp (peak/nameplate) rating here, matching
            # `ml.forecast.pv_kw_per_kwp`'s per-kWp contract -- `domain/ders.py`'s `PV` model has
            # no separate kWp field yet (S8), so this is a documented unit assumption, not a bug.
            result.append(pv.capacity_kw * kw_per_kwp[min(hours_ahead, len(kw_per_kwp) - 1)])
        return tuple(result)

    # --- solution -> actions -------------------------------------------------------------------

    def _actions_from(
        self, solution: OptimSolution, problem: OptimProblem, state: SimState
    ) -> Actions:
        floors = _critical_floor_kw(state)
        genset_on, genset_level, residual = _commit_gensets(problem, solution, floors)
        setpoints, _ = _storage_setpoints(problem, solution, residual)
        # No breaker cuts in energised cells. The only vocabulary for them is a whole-cell T3/T4 cut,
        # which over-shed badly (lviv_strike: 2.6 GWh more T3 unserved than the rotation baseline).
        # Grid-side curtailment is left to the Stepper's import-cap enforcement, which sheds T4 up,
        # pro rata -- the same order as this model's tier weights (docs/MODEL.md §10).
        return Actions(
            der_setpoints_kw=setpoints,
            genset_on=genset_on,
            genset_level_kw=genset_level,
            pv_curtailment_kw={
                pv.id: max(0.0, pv.forecast_kw[0] - solution.pv_kw.get((pv.id, 0), 0.0))
                for pv in problem.pvs
            },
            islanding_mode="coordinated",
            grid_connected_der=self.grid_connected_der,
            planned_vs_applied=_planned_vs_applied(problem, solution, genset_level, setpoints),
        )


def _loads(
    cells: tuple[str, ...], demand: tuple[dict[str, dict[Tier, TierDemand]], ...]
) -> tuple[LoadSpec, ...]:
    """One `LoadSpec` per (cell, tier) that carries demand anywhere in the horizon."""
    loads: list[LoadSpec] = []
    for cell in cells:
        for tier in Tier:
            essential = tuple(
                tick_demand.get(cell, {}).get(tier, _ZERO_DEMAND).essential_kw
                for tick_demand in demand
            )
            comfort = tuple(
                tick_demand.get(cell, {}).get(tier, _ZERO_DEMAND).comfort_kw
                for tick_demand in demand
            )
            if any(essential) or any(comfort):
                loads.append(LoadSpec(cell, tier, essential, comfort))
    return tuple(loads)


def _critical_floor_kw(state: SimState) -> dict[str, float]:
    """Essential demand of the never-shed tiers in each **de-energised** cell.

    This is the floor no emitted intent may fall below. The MILP's plan is exact but advisory: the
    Stepper re-derives the dispatch from the capacity each cell is *offered*, with a flow that the
    plan's routing does not survive intact, so a genset or pack throttled to the plan can leave the
    hospital in its own cell short. Commanding at least the local critical load is what an operator
    would do, and it makes the commitment a superset of the gensets-only baseline's rather than a
    noise-sensitive fraction of it. An energised cell gets no floor -- its feeder is live.
    """
    return {
        cell: sum(demands.get(tier, _ZERO_DEMAND).essential_kw for tier in CRITICAL_TIERS)
        for cell, demands in state.demand_by_cell.items()
        if cell not in state.energised_cells
    }


def _commit_gensets(
    problem: OptimProblem, solution: OptimSolution, floors: dict[str, float]
) -> tuple[dict[str, bool], dict[str, float], dict[str, float]]:
    """Genset on/off and partial-load level: the plan, raised to the local critical floor.

    A cell's floor is split across its gensets in proportion to rating. Returns (on, level, residual
    floors): what the gensets cannot carry, for the cell's storage to pick up. `floors` is not changed.
    """
    rated_by_cell: dict[str, float] = {}
    for genset in problem.gensets:
        rated_by_cell[genset.cell_id] = rated_by_cell.get(genset.cell_id, 0.0) + genset.kw

    genset_on: dict[str, bool] = {}
    genset_level: dict[str, float] = {}
    covered: dict[str, float] = {}
    for genset in problem.gensets:
        rated_total = rated_by_cell[genset.cell_id]
        need = floors.get(genset.cell_id, 0.0)
        share = min(genset.kw, need * genset.kw / rated_total) if need > 0 and rated_total > 0 else 0.0
        level = max(solution.genset_kw.get((genset.id, 0), 0.0), share)
        committed = solution.genset_on.get((genset.id, 0), False) or level > 0
        genset_on[genset.id] = committed
        genset_level[genset.id] = min(genset.kw, level) if committed else 0.0
        covered[genset.cell_id] = covered.get(genset.cell_id, 0.0) + genset_level[genset.id]

    residual = {
        cell_id: max(0.0, need - covered.get(cell_id, 0.0)) for cell_id, need in floors.items()
    }
    return genset_on, genset_level, residual


def _planned_storage_kw(solution: OptimSolution, storage_id: str) -> float:
    return solution.storage_charge_kw.get((storage_id, 0), 0.0) - solution.storage_discharge_kw.get(
        (storage_id, 0), 0.0
    )


def _storage_setpoints(
    problem: OptimProblem, solution: OptimSolution, floors: dict[str, float]
) -> tuple[dict[str, float], dict[str, float]]:
    """Signed setpoints (negative = export): the plan, deepened to cover any critical load the
    cell's gensets could not carry -- but never past what the pack can deliver this tick from its
    energy above reserve (H4). Returns (setpoints, residual floors); `floors` is not changed."""
    residual = dict(floors)
    setpoints: dict[str, float] = {}
    for storage in problem.storages:
        planned = _planned_storage_kw(solution, storage.id)
        need = residual.get(storage.cell_id, 0.0)
        if need > 0:
            extractable_kw = (
                max(0.0, storage.energy_kwh_0 - storage.reserve_kwh)
                * storage.extraction_at(0) * storage.eta_discharge / problem.dt_at(0)
            )
            cover = min(need, storage.p_discharge_kw[0], extractable_kw)
            if cover > 0:
                planned = min(planned, -cover)
                residual[storage.cell_id] = need - cover
        setpoints[storage.id] = planned
    return setpoints, residual


def _planned_vs_applied(
    problem: OptimProblem,
    solution: OptimSolution,
    genset_level: dict[str, float],
    setpoints: dict[str, float],
) -> dict[str, tuple[float, float]]:
    """(planned, applied) kW for every dispatched asset, so the API can show where the critical-load
    floor overrode the optimiser."""
    rows = {
        genset.id: (solution.genset_kw.get((genset.id, 0), 0.0), genset_level[genset.id])
        for genset in problem.gensets
    }
    rows.update(
        {s.id: (_planned_storage_kw(solution, s.id), setpoints[s.id]) for s in problem.storages}
    )
    return rows

