"""The twin as a prior: what Lumen believes about the city when the plant does not say.

A live feed is always partial. A city that has mapped three T0 metering points and nothing else
still needs a complete `SimState` for the controller to decide on, and it needs the gaps filled
with something defensible rather than zeros. The city pack already contains exactly that: a
synthetic load model per cell, tier and hour (`data/synth_loads.py`), a DER fleet with real
ratings, and the feeder graph. `TwinPrior` is a thin read-only view over the same `Stepper` the
batch path builds, so a substituted value is *identical* to what the simulator would have used --
which is what makes the shadow-mode comparison meaningful.

Nothing here mutates the Stepper; only its public, pure `demand_by_cell` is called.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from lumen_sim.api.registry import ScenarioContext, build_context
from lumen_sim.api.runs import build_stepper
from lumen_sim.data.synth_loads import (
    TierDemand,
    residential_demand_kw,
    site_demand_kw,
)
from lumen_sim.domain import City, Site, Tier
from lumen_sim.engine.clock import TICK_MINUTES
from lumen_sim.engine.der_dynamics import v2g_pool_capacity_kwh
from lumen_sim.engine.hazards import energised_cells_at_tick
from lumen_sim.engine.site_local import RESIDENTIAL_HOST_PREFIX, HostLoad
from lumen_sim.engine.stepper import Stepper

__all__ = ["TwinPrior"]

#: How far a live session's prior reaches before the weather series is tiled again (one week).
LIVE_HORIZON_TICKS = 4 * 24 * 7


@dataclass(frozen=True)
class TwinPrior:
    """A city twin pinned to a wall-clock start, answering "what would we expect at tick N".

    `hazard_aware` is False for a live session -- a real city is energised unless telemetry says
    otherwise, and a scripted hazard timeline would invent outages that are not happening. It is
    True for `SimulatedPlant` and for a replay of a scenario, where the timeline *is* the ground
    truth being replayed.
    """

    ctx: ScenarioContext
    stepper: Stepper
    start: datetime
    horizon_ticks: int = LIVE_HORIZON_TICKS
    hazard_aware: bool = False
    _sites_by_cell: dict[str, list[Site]] = field(default_factory=dict, repr=False)

    @classmethod
    def from_scenario(
        cls,
        scenario_id: str,
        *,
        start: datetime | None = None,
        horizon_ticks: int = LIVE_HORIZON_TICKS,
        hazard_aware: bool = False,
    ) -> TwinPrior:
        """Builds the prior from a bundled scenario's city pack, DER fleet and weather series.

        `start` pins tick 0 to a wall clock (a live session's own start); the scenario's own start
        is used when it is `None`. The weather series is tiled over `horizon_ticks` so a live
        session outliving a 24-hour series keeps a sane diurnal temperature instead of running off
        the end of the list -- documented approximation, and any mapped `weather.temp_c` point
        overrides it anyway.
        """
        ctx = build_context(scenario_id)
        stepper = build_stepper(ctx, horizon_ticks)
        series = ctx.scenario.weather_series_c
        tiled = tuple(series[i % len(series)] for i in range(max(horizon_ticks, len(series))))
        pinned = stepper.__class__(
            **{
                **{f: getattr(stepper, f) for f in _STEPPER_FIELDS},
                "weather_by_tick": tiled,
                "start": start or ctx.scenario.start,
            }
        )
        by_cell: dict[str, list[Site]] = defaultdict(list)
        for site in ctx.city.sites:
            by_cell[site.cell_id].append(site)
        return cls(
            ctx=ctx,
            stepper=pinned,
            start=pinned.start,
            horizon_ticks=horizon_ticks,
            hazard_aware=hazard_aware,
            _sites_by_cell=dict(by_cell),
        )

    # --- what the prior can answer ------------------------------------------------------------

    @property
    def city(self) -> City:
        return self.ctx.city

    @property
    def all_cell_ids(self) -> frozenset[str]:
        return frozenset(c.id for c in self.ctx.city.cells)

    def tick_time(self, tick: int) -> datetime:
        return self.start + timedelta(minutes=TICK_MINUTES * tick)

    def _clamped(self, tick: int) -> int:
        """Ticks past the tiled horizon hold the last modelled value rather than raising."""
        return max(0, min(tick, len(self.stepper.weather_by_tick) - 1))

    def temperature_c(self, tick: int) -> float:
        return self.stepper.weather_by_tick[self._clamped(tick)]

    def demand_by_cell(
        self, tick: int, activated_shelter_ids: frozenset[str] = frozenset()
    ) -> dict[str, dict[Tier, TierDemand]]:
        """The synthetic load model for this tick -- the same call the batch Stepper makes."""
        return self.stepper.demand_by_cell(self._clamped(tick), self._sites_by_cell, activated_shelter_ids)

    def energised_cells(self, tick: int) -> frozenset[str]:
        if not self.hazard_aware:
            return self.all_cell_ids
        return energised_cells_at_tick(
            self._clamped(tick), self.all_cell_ids, self.ctx.scenario.hazard_events
        )

    @property
    def grid_import_cap_kw(self) -> float | None:
        return self.ctx.grid_import_cap_kw

    def host_by_asset(self) -> dict[str, str]:
        return self.stepper.host_by_asset()

    def host_loads(
        self, host_keys: frozenset[str], tick: int, temp_c: float,
        activated_shelter_ids: frozenset[str] = frozenset(),
    ) -> dict[str, HostLoad]:
        """Site-local host demands, from the same public load model the Stepper uses.

        Deliberately duplicated rather than reaching into `Stepper._host_loads` (private, and
        `stepper.py` is out of this worker's write scope) -- see docs/LIVE.md §7 for the one-line
        refactor that would remove this copy.
        """
        tick_time = self.tick_time(tick)
        sites_by_id = {s.id: s for s in self.ctx.city.sites}
        population = {c.id: c.population_estimate for c in self.ctx.city.cells}
        city_id = self.ctx.city.id
        loads: dict[str, HostLoad] = {}
        for key in host_keys:
            if key.startswith(RESIDENTIAL_HOST_PREFIX):
                cell_id = key.removeprefix(RESIDENTIAL_HOST_PREFIX)
                demand = residential_demand_kw(population.get(cell_id, 0), tick_time, temp_c, city_id)
                loads[key] = HostLoad(cell_id, Tier.T3, demand)
            elif key in sites_by_id:
                site = sites_by_id[key]
                demand = site_demand_kw(site, tick_time, temp_c, city_id, activated_shelter_ids)
                loads[key] = HostLoad(site.cell_id, site.tier, demand)
        return loads

    def initial_energy_kwh(self) -> dict[str, float]:
        """Starting pack energy per storage asset -- the Stepper's own initialisation."""
        energy = {c.id: v2g_pool_capacity_kwh(c) * c.soc_mean for c in self.ctx.fleet.ev_clusters}
        energy.update({b.id: b.capacity_kwh * b.soc for b in self.ctx.fleet.batteries})
        return energy

    def capacity_kwh(self) -> dict[str, float]:
        capacity = {c.id: v2g_pool_capacity_kwh(c) for c in self.ctx.fleet.ev_clusters}
        capacity.update({b.id: b.capacity_kwh for b in self.ctx.fleet.batteries})
        return capacity

    def initial_fuel_kwh(self) -> dict[str, float]:
        return {g.id: g.kw * g.fuel_hours for g in self.ctx.fleet.gensets}

    def asset_ids(self) -> frozenset[str]:
        fleet = self.ctx.fleet
        return frozenset(a.id for a in (*fleet.ev_clusters, *fleet.batteries, *fleet.gensets))

    def cell_of_asset(self) -> dict[str, str]:
        fleet = self.ctx.fleet
        return {
            a.id: a.cell_id for a in (*fleet.ev_clusters, *fleet.batteries, *fleet.gensets)
        }

    def cell_district_id(self) -> dict[str, str]:
        return {c.id: c.district_id for c in self.ctx.city.cells}


#: Stepper fields copied verbatim when re-pinning its clock (everything but start/weather).
_STEPPER_FIELDS = (
    "city", "hazard_events", "activated_shelter_ids", "gensets", "ev_clusters", "batteries",
    "grid_import_cap_kw", "damaged_edges", "autonomous_backup_ids", "asset_host_site_ids",
    "charger_fleets", "risk_signals_by_tick", "risk_hysteresis_ticks",
)
