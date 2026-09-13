"""Turning controller intents into the per-cell DER capacity the dispatch actually draws on.

S2 had exactly one kind of source -- a genset, offered at its full rating whenever the controller
asked for it. S3 adds partial-load gensets (`Actions.genset_level_kw`) and signed storage setpoints
(`Actions.der_setpoints_kw`, EV clusters and batteries), each bounded by its own energy budget. All
of them reduce to the same thing from the dispatch's point of view: an `offered_kw` per asset,
summed per cell.

Attribution runs the other way afterwards. `allocate_island` reports how much of a cell's *own*
capacity it drew, and that total has to be split back across the cell's sources so fuel and SoC
deplete correctly. The split is proportional to what each source offered -- the same documented
simplification S2 already used for a cell hosting several gensets (see docs/ENGINE.md), now applied
across asset types as well.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from enum import StrEnum

from lumen_sim.engine.clock import TICK_HOURS
from lumen_sim.engine.state import BatteryRuntime, EVClusterRuntime, GensetRuntime


class DerKind(StrEnum):
    genset = "genset"
    storage = "storage"


@dataclass(frozen=True)
class DerSource:
    """One asset's offer for one tick: how many kW the dispatch may draw from it, and at what
    discharge efficiency that draw depletes its stored energy (1.0 for a genset -- `fuel_kwh` is
    already an energy budget at the shaft, see `der_dynamics.burn_genset_fuel`)."""

    asset_id: str
    cell_id: str
    kind: DerKind
    offered_kw: float
    eta_discharge: float = 1.0


def genset_sources(
    gensets: tuple[GensetRuntime, ...], level_kw: dict[str, float]
) -> tuple[DerSource, ...]:
    """Every `on` genset, offered at its rating or at the controller's partial-load level.

    A level below the minimum-load floor is raised to it: a diesel set cannot idle below its floor,
    so a controller asking for less gets the floor (the surplus is spilled, exactly as the MILP's
    own spill variable models it).
    """
    sources = []
    for genset in gensets:
        if not genset.on:
            continue
        requested = level_kw.get(genset.id)
        if requested is None:
            offered = genset.kw
        else:
            floor = genset.min_load_frac * genset.kw
            offered = min(genset.kw, max(floor, requested))
        if offered > 0:
            sources.append(
                DerSource(genset.id, genset.cell_id, DerKind.genset, offered, eta_discharge=1.0)
            )
    return tuple(sources)


def _storage_offer(requested_kw: float, power_cap_kw: float, energy_kwh: float, eta: float) -> float:
    """How much a pack can actually deliver this tick: the smaller of what was asked for, its
    power rating, and what its remaining usable energy supports over one tick."""
    energy_limited_kw = energy_kwh * eta / TICK_HOURS if TICK_HOURS > 0 else 0.0
    return max(0.0, min(requested_kw, power_cap_kw, energy_limited_kw))


def storage_sources(
    ev_clusters: tuple[EVClusterRuntime, ...],
    batteries: tuple[BatteryRuntime, ...],
    setpoints_kw: dict[str, float],
    eta_discharge: float,
) -> tuple[DerSource, ...]:
    """Discharge offers from every asset the controller gave a negative (export) setpoint.

    EV clusters are already reserve-adjusted and cold-derated by `der_dynamics.ev_cluster_runtime`;
    batteries carry no owner reserve, so their whole stored energy is available. A cold EV source
    depletes at `eta x extraction_factor`: its deliverable energy is only that share of what it holds.
    """
    sources = []
    for cluster in ev_clusters:
        requested = max(0.0, -setpoints_kw.get(cluster.id, 0.0))
        offered = _storage_offer(
            requested, cluster.available_kw_discharge, cluster.available_kwh, eta_discharge
        )
        if offered > 0:
            sources.append(
                DerSource(
                    cluster.id, cluster.cell_id, DerKind.storage, offered,
                    eta_discharge * cluster.extraction_factor,
                )
            )
    for battery in batteries:
        requested = max(0.0, -setpoints_kw.get(battery.id, 0.0))
        offered = _storage_offer(
            requested, battery.p_discharge_kw, battery.capacity_kwh * battery.soc, eta_discharge
        )
        if offered > 0:
            sources.append(
                DerSource(battery.id, battery.cell_id, DerKind.storage, offered, eta_discharge)
            )
    return tuple(sources)


def capacity_by_cell(sources: tuple[DerSource, ...]) -> dict[str, float]:
    by_cell: dict[str, float] = defaultdict(float)
    for source in sources:
        by_cell[source.cell_id] += source.offered_kw
    return dict(by_cell)


def capacity_by_cell_kind(sources: tuple[DerSource, ...]) -> dict[str, dict[str, float]]:
    """Offered kW per cell per source kind -- the island executor prices each kind separately."""
    by_cell: dict[str, dict[str, float]] = defaultdict(dict)
    for source in sources:
        kinds = by_cell[source.cell_id]
        kinds[source.kind] = kinds.get(source.kind, 0.0) + source.offered_kw
    return dict(by_cell)


def attribute_production_by_kind(
    produced_kw_by_cell_kind: dict[tuple[str, str], float], sources: tuple[DerSource, ...]
) -> dict[str, float]:
    """Splits each (cell, kind)'s drawn-on capacity across its sources, proportional to their offers."""
    by_key: dict[tuple[str, str], list[DerSource]] = defaultdict(list)
    for source in sources:
        by_key[(source.cell_id, source.kind)].append(source)

    produced: dict[str, float] = {}
    for key, total_kw in produced_kw_by_cell_kind.items():
        key_sources = by_key.get(key, ())
        offered_total = sum(s.offered_kw for s in key_sources)
        if offered_total <= 0:
            continue
        for source in key_sources:
            produced[source.asset_id] = total_kw * (source.offered_kw / offered_total)
    return produced


def attribute_production(
    produced_kw_by_cell: dict[str, float], sources: tuple[DerSource, ...]
) -> dict[str, float]:
    """Splits each cell's drawn-on capacity across its sources, proportional to what they offered."""
    by_cell: dict[str, list[DerSource]] = defaultdict(list)
    for source in sources:
        by_cell[source.cell_id].append(source)

    produced: dict[str, float] = {}
    for cell_id, total_kw in produced_kw_by_cell.items():
        cell_sources = by_cell.get(cell_id, ())
        offered_total = sum(s.offered_kw for s in cell_sources)
        if offered_total <= 0:
            continue
        for source in cell_sources:
            produced[source.asset_id] = total_kw * (source.offered_kw / offered_total)
    return produced


def charge_energy_kwh(
    setpoint_kw: float, available_kw_charge: float, headroom_kwh: float, eta_charge: float
) -> float:
    """Energy a positive (import) setpoint actually puts into a pack over one tick.

    Bounded by the charger power available this tick and by the room left in the pack. Only called
    for grid-served cells: a dark cell has no supply to charge from (see docs/MODEL.md "Known gaps").
    """
    if setpoint_kw <= 0:
        return 0.0
    delivered_kw = min(setpoint_kw, max(0.0, available_kw_charge))
    return min(delivered_kw * eta_charge * TICK_HOURS, max(0.0, headroom_kwh))
