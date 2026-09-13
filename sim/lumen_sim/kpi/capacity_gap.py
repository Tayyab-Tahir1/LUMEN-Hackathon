"""Capacity-gap KPI (docs/MODEL.md §10a): critical-tier essential demand vs available DER power at
the worst hour, as a first-class, importable calculation -- the pitch-slide number that
`scenarios/run_compare.py`'s `capacity_gap_line` only ever printed as a string. Same math, factored
out so the API can serve it as structured data.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from lumen_sim.data.synth_fleet import cold_weather_capacity_factor
from lumen_sim.data.synth_loads import cell_demand_kw
from lumen_sim.domain import Battery, City, EVCluster, Genset, Tier
from lumen_sim.engine.clock import TICK_MINUTES, TICKS_PER_HOUR

DEFAULT_CRITICAL_TIERS: tuple[Tier, ...] = (Tier.T0D, Tier.T0, Tier.T1)


@dataclass(frozen=True)
class CapacityGapResult:
    """Power-only snapshot at the worst hour. A positive `gap_kw` means the critical tiers cannot
    all be carried at that hour even with every asset committed, whatever the controller does."""

    worst_hour: int
    demand_kw: float
    gensets_kw: float
    v2g_kw: float
    backup_packs_kw: float
    gap_kw: float


def capacity_gap(
    city: City,
    ev_clusters: tuple[EVCluster, ...],
    gensets: tuple[Genset, ...],
    batteries: tuple[Battery, ...],
    weather_series_c: tuple[float, ...],
    start: datetime,
    critical_tiers: tuple[Tier, ...] = DEFAULT_CRITICAL_TIERS,
) -> CapacityGapResult:
    """DER = rated genset kW + EV discharge rating at that hour's plug-in availability and cold
    derate + backup-pack discharge rating, sampled once per hour across `weather_series_c`."""
    sites_by_cell: dict[str, list] = {}
    for site in city.sites:
        sites_by_cell.setdefault(site.cell_id, []).append(site)

    gensets_kw = sum(g.kw for g in gensets)
    backup_packs_kw = sum(b.p_discharge_kw for b in batteries)

    worst: tuple[float, float, float, int] | None = None
    for tick in range(0, len(weather_series_c), TICKS_PER_HOUR):
        tick_time = start + timedelta(minutes=TICK_MINUTES * tick)
        temp_c = weather_series_c[tick]
        demand_kw = sum(
            demand[tier].essential_kw
            for cell in city.cells
            for demand in [cell_demand_kw(cell, sites_by_cell.get(cell.id, ()), tick_time, temp_c, city.id)]
            for tier in critical_tiers
        )
        cold = cold_weather_capacity_factor(temp_c)
        v2g_kw = sum(
            cluster.p_discharge_kw_total * cluster.availability_by_hour[tick_time.hour] * cold
            for cluster in ev_clusters
        )
        gap_kw = demand_kw - (gensets_kw + v2g_kw + backup_packs_kw)
        if worst is None or gap_kw > worst[0]:
            worst = (gap_kw, demand_kw, v2g_kw, tick_time.hour)

    gap_kw, demand_kw, v2g_kw, worst_hour = worst
    return CapacityGapResult(
        worst_hour=worst_hour, demand_kw=demand_kw, gensets_kw=gensets_kw, v2g_kw=v2g_kw,
        backup_packs_kw=backup_packs_kw, gap_kw=gap_kw,
    )


@dataclass(frozen=True)
class CapacityGapLever:
    """One documented, hand-worked lever against the same worst-hour gap (docs/MODEL.md §10a's
    "Levers" table) -- static reference data, not derived from `capacity_gap()`'s own computation,
    since the levers model interventions (holding a bus depot for V2G, raising the private V2G
    share, siting gensets at the water works) that nothing in the domain model simulates yet."""

    label: str
    added_kw: float
    closes_gap_alone: bool


# Scenario id -> its documented lever breakdown, only for the presets docs/MODEL.md §10a actually
# worked through by hand (today: `tallinn_coldsnap`'s 08:00 worst hour). `None`/absent for every
# other scenario -- M6 exposes this "where known" rather than fabricating numbers for scenarios
# nobody has worked the levers for.
LEVER_BREAKDOWNS: dict[str, tuple[CapacityGapLever, ...]] = {
    "tallinn_coldsnap": (
        CapacityGapLever("Hold the bus depot for V2G (60 buses, 21 MWh, 9 MW rating)", 5670.0, False),
        CapacityGapLever("Private V2G share 15% -> 30%", 4042.0, False),
        CapacityGapLever("Gensets at the water works (1 site, 1.2x its own essential peak)", 108.0, False),
    ),
}


def capacity_gap_levers(scenario_id: str) -> tuple[CapacityGapLever, ...] | None:
    """The documented lever breakdown for `scenario_id`, or `None` if nobody has worked it out."""
    return LEVER_BREAKDOWNS.get(scenario_id)
