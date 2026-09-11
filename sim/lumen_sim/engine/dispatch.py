"""Per-tick, per-cell power allocation: the engine invariant every controller must respect.

`allocate_cell` is the single place that decides what gets served vs shed in one cell at one
tick. It guarantees, by construction rather than by post-hoc checking:
  1. energy balance -- `served + shed == demand` and `grid_kw + der_kw == served`, per tier, per
     essential/comfort split;
  2. essential demand is served across *every* tier (T0-D through T4) before any tier's comfort
     demand is touched -- so a lower tier's essential draw is protected ahead of a higher tier's
     comfort margin, and within the essential pass, T0-D/T0 are served first and never shed while
     capacity remains unallocated.
Controllers (baselines, degraded, future MILP) only decide *inputs* here: whether a cell's grid is
available this tick, and how much DER capacity to make available to it.
"""

from __future__ import annotations

from dataclasses import dataclass

from lumen_sim.data.synth_loads import TierDemand
from lumen_sim.domain import Tier

_PRIORITY_ORDER: tuple[Tier, ...] = tuple(sorted(Tier, key=lambda t: -t.weight))


@dataclass(frozen=True)
class TierDispatch:
    """One tier's outcome for one tick, essential and comfort tracked separately."""

    essential_served_kw: float
    essential_shed_kw: float
    comfort_served_kw: float
    comfort_shed_kw: float

    @property
    def served_kw(self) -> float:
        return self.essential_served_kw + self.comfort_served_kw

    @property
    def shed_kw(self) -> float:
        return self.essential_shed_kw + self.comfort_shed_kw


_FULLY_SERVED_ZERO = TierDispatch(0.0, 0.0, 0.0, 0.0)


@dataclass(frozen=True)
class CellDispatchResult:
    """One cell's outcome for one tick."""

    dispatch_by_tier: dict[Tier, TierDispatch]
    grid_kw: float
    der_kw: float


def allocate_cell(
    demand_by_tier: dict[Tier, TierDemand], grid_available: bool, der_capacity_kw: float
) -> CellDispatchResult:
    """Allocates one cell's demand to grid (if available) or DER capacity (two-phase priority)."""
    if grid_available:
        dispatch = {}
        for tier in _PRIORITY_ORDER:
            d = demand_by_tier.get(tier, TierDemand(0.0, 0.0))
            dispatch[tier] = TierDispatch(d.essential_kw, 0.0, d.comfort_kw, 0.0)
        total = sum(t.served_kw for t in dispatch.values())
        return CellDispatchResult(dispatch, grid_kw=total, der_kw=0.0)

    remaining = max(0.0, der_capacity_kw)
    essential_served: dict[Tier, float] = {}
    for tier in _PRIORITY_ORDER:
        e = demand_by_tier.get(tier, TierDemand(0.0, 0.0)).essential_kw
        s = min(e, remaining)
        essential_served[tier] = s
        remaining -= s

    comfort_served: dict[Tier, float] = {}
    for tier in _PRIORITY_ORDER:
        c = demand_by_tier.get(tier, TierDemand(0.0, 0.0)).comfort_kw
        s = min(c, remaining)
        comfort_served[tier] = s
        remaining -= s

    dispatch = {}
    for tier in _PRIORITY_ORDER:
        d = demand_by_tier.get(tier, TierDemand(0.0, 0.0))
        e_served = essential_served[tier]
        c_served = comfort_served[tier]
        dispatch[tier] = TierDispatch(
            e_served, d.essential_kw - e_served, c_served, d.comfort_kw - c_served
        )
    der_kw = sum(t.served_kw for t in dispatch.values())
    return CellDispatchResult(dispatch, grid_kw=0.0, der_kw=der_kw)


def allocate_cell_partial_grid(
    demand_by_tier: dict[Tier, TierDemand], exempt_tiers: frozenset[Tier], der_capacity_kw: float
) -> CellDispatchResult:
    """Like `allocate_cell`, but `exempt_tiers` stay grid-served even though the rest of the
    cell's demand is treated as de-energised (grid-cut tiers fall back to DER, priority order).

    Used for a cell forced off by a tier-exempt rotation (e.g. Lviv's 6x2 groups), where critical
    loads stay on a priority feeder while T3/T4 are actually curtailed.
    """
    zero = TierDemand(0.0, 0.0)
    exempt_demand = {t: (d if t in exempt_tiers else zero) for t, d in demand_by_tier.items()}
    cut_demand = {t: (d if t not in exempt_tiers else zero) for t, d in demand_by_tier.items()}
    exempt_result = allocate_cell(exempt_demand, grid_available=True, der_capacity_kw=0.0)
    cut_result = allocate_cell(cut_demand, grid_available=False, der_capacity_kw=der_capacity_kw)

    dispatch = {}
    for tier in demand_by_tier:
        a = exempt_result.dispatch_by_tier.get(tier, _FULLY_SERVED_ZERO)
        b = cut_result.dispatch_by_tier.get(tier, _FULLY_SERVED_ZERO)
        dispatch[tier] = TierDispatch(
            a.essential_served_kw + b.essential_served_kw,
            a.essential_shed_kw + b.essential_shed_kw,
            a.comfort_served_kw + b.comfort_served_kw,
            a.comfort_shed_kw + b.comfort_shed_kw,
        )
    return CellDispatchResult(dispatch, grid_kw=exempt_result.grid_kw, der_kw=cut_result.der_kw)
