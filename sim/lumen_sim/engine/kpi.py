"""Run-level KPIs: per-tier served/shed energy and the survival-hours clock.

Survival hours for a tier end at the first tick whose essential shortfall is *material*: more than
1 % of that tier's city-wide essential demand at that tick, and more than 5 kW. The strict "any
shortfall at all" clock is kept alongside it. Under the strict rule a 3 kW telecom mast in one of
119 cells moved a city-wide figure by hours, which says more about the metric than about resilience.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from lumen_sim.domain import FleetType, Tier
from lumen_sim.engine.clock import TICK_HOURS
from lumen_sim.engine.dispatch import CellDispatchResult

SHORTFALL_FRACTION = 0.01
SHORTFALL_FLOOR_KW = 5.0
_ANY_SHORTFALL_KW = 1e-9


def essential_shortfall_is_material(shed_kw: float, demand_kw: float) -> bool:
    """True when a tier's essential shortfall exceeds max(1 % of its essential demand, 5 kW)."""
    return shed_kw > max(SHORTFALL_FRACTION * demand_kw, SHORTFALL_FLOOR_KW)


@dataclass
class RunTotals:
    """Mutable accumulators for one `Stepper.run`."""

    essential_served: dict[Tier, float]
    essential_shed: dict[Tier, float]
    comfort_served: dict[Tier, float]
    comfort_shed: dict[Tier, float]
    first_material_shed_tick: dict[Tier, int | None]
    first_any_shed_tick: dict[Tier, int | None]
    ev_discharged_kwh: dict[FleetType, float]
    battery_discharged_kwh: float = 0.0
    genset_fuel_kwh_used: float = 0.0
    import_cap_shed_kwh: float = 0.0
    ticks_import_cap_enforced: int = 0
    max_island_cell_count: int = 0
    ticks_with_active_pooling: int = 0
    produced_kwh_by_asset: dict[str, float] = field(default_factory=dict)  # delivered to load
    charged_kwh_by_asset: dict[str, float] = field(default_factory=dict)  # drawn from the grid
    fuel_kwh_used_by_genset: dict[str, float] = field(default_factory=dict)

    @staticmethod
    def add(totals: dict[str, float], key: str, kwh: float) -> None:
        totals[key] = totals.get(key, 0.0) + kwh

    @classmethod
    def empty(cls) -> RunTotals:
        return cls(
            essential_served=dict.fromkeys(Tier, 0.0),
            essential_shed=dict.fromkeys(Tier, 0.0),
            comfort_served=dict.fromkeys(Tier, 0.0),
            comfort_shed=dict.fromkeys(Tier, 0.0),
            first_material_shed_tick=dict.fromkeys(Tier, None),
            first_any_shed_tick=dict.fromkeys(Tier, None),
            ev_discharged_kwh=dict.fromkeys(FleetType, 0.0),
        )

    def accumulate(self, results: dict[str, CellDispatchResult], tick: int) -> None:
        """Folds one tick's per-cell dispatch into the energy totals and both survival clocks."""
        shed_kw = dict.fromkeys(Tier, 0.0)
        demand_kw = dict.fromkeys(Tier, 0.0)
        for result in results.values():
            for tier in Tier:
                disp = result.dispatch_by_tier[tier]
                self.essential_served[tier] += disp.essential_served_kw * TICK_HOURS
                self.essential_shed[tier] += disp.essential_shed_kw * TICK_HOURS
                self.comfort_served[tier] += disp.comfort_served_kw * TICK_HOURS
                self.comfort_shed[tier] += disp.comfort_shed_kw * TICK_HOURS
                shed_kw[tier] += disp.essential_shed_kw
                demand_kw[tier] += disp.essential_served_kw + disp.essential_shed_kw
        for tier in Tier:
            if shed_kw[tier] > _ANY_SHORTFALL_KW and self.first_any_shed_tick[tier] is None:
                self.first_any_shed_tick[tier] = tick
            if (
                essential_shortfall_is_material(shed_kw[tier], demand_kw[tier])
                and self.first_material_shed_tick[tier] is None
            ):
                self.first_material_shed_tick[tier] = tick


def survival_hours(first_shed_tick: dict[Tier, int | None], n_ticks: int) -> dict[Tier, float]:
    return {
        tier: (tick if tick is not None else n_ticks) * TICK_HOURS
        for tier, tick in first_shed_tick.items()
    }
