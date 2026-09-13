"""Site-local DER dispatch: the islanding mode of current practice (see `engine/tick_dispatch.py`).

Every DER asset serves only the load it is wired to. A hospital genset sits behind the hospital's
automatic transfer switch, a siren's UPS pack behind the siren, a home V2G car behind its own house
(V2H, modelled as the cell's residential T3 load). No power crosses a site boundary -- not to the
next cell, not even to another site in the same cell -- and no island is formed. An asset with no
host (a bus depot, a van fleet, a genset nobody wired to a site) serves nothing in this mode.
"""

from __future__ import annotations

from dataclasses import dataclass

from lumen_sim.data.synth_loads import TierDemand
from lumen_sim.domain import Tier
from lumen_sim.engine.der_sources import DerSource
from lumen_sim.engine.dispatch import CellDispatchResult, TierDispatch

RESIDENTIAL_HOST_PREFIX = "residential:"
_ZERO_DEMAND = TierDemand(0.0, 0.0)


def residential_host_key(cell_id: str) -> str:
    """Host key of a cell's residential load, which private V2G cars serve in V2H mode."""
    return RESIDENTIAL_HOST_PREFIX + cell_id


@dataclass(frozen=True)
class HostLoad:
    """The demand behind one host connection this tick: a site, or a cell's residential load."""

    cell_id: str
    tier: Tier
    demand: TierDemand


def site_local_dispatch(
    demand_by_cell: dict[str, dict[Tier, TierDemand]],
    der_tiers_by_cell: dict[str, frozenset[Tier]],
    host_loads: dict[str, HostLoad],
    host_by_asset: dict[str, str],
    sources: tuple[DerSource, ...],
) -> tuple[dict[str, CellDispatchResult], dict[str, float]]:
    """Returns (per-cell results, kW each asset produced) for the cells in `der_tiers_by_cell`.

    `der_tiers_by_cell` names, per cell, the tiers without grid supply (all of them for a dark cell;
    the rotating tiers of a tier-exempt cut). The other tiers are grid-served in full. Each source
    serves its host load essential-first, then comfort, up to its offer; several sources on one host
    fill it in asset-id order.
    """
    remaining = {key: [load.demand.essential_kw, load.demand.comfort_kw] for key, load in host_loads.items()}
    served = {cell: {tier: [0.0, 0.0] for tier in Tier} for cell in der_tiers_by_cell}
    produced: dict[str, float] = {}
    for source in sorted(sources, key=lambda s: s.asset_id):
        key = host_by_asset.get(source.asset_id)
        load = host_loads.get(key) if key is not None else None
        if (
            load is None
            or load.cell_id != source.cell_id
            or load.tier not in der_tiers_by_cell.get(load.cell_id, frozenset())
        ):
            continue
        left_kw = source.offered_kw
        for phase in (0, 1):
            take = min(left_kw, remaining[key][phase])
            remaining[key][phase] -= take
            left_kw -= take
            served[load.cell_id][load.tier][phase] += take
        delivered = source.offered_kw - left_kw
        if delivered > 0:
            produced[source.asset_id] = produced.get(source.asset_id, 0.0) + delivered

    results: dict[str, CellDispatchResult] = {}
    for cell, der_tiers in der_tiers_by_cell.items():
        dispatch: dict[Tier, TierDispatch] = {}
        grid_kw = der_kw = 0.0
        for tier in Tier:
            demand = demand_by_cell[cell].get(tier, _ZERO_DEMAND)
            if tier in der_tiers:
                essential = min(demand.essential_kw, served[cell][tier][0])
                comfort = min(demand.comfort_kw, served[cell][tier][1])
                der_kw += essential + comfort
            else:
                essential, comfort = demand.essential_kw, demand.comfort_kw
                grid_kw += essential + comfort
            dispatch[tier] = TierDispatch(
                essential, demand.essential_kw - essential, comfort, demand.comfort_kw - comfort
            )
        results[cell] = CellDispatchResult(dispatch, grid_kw=grid_kw, der_kw=der_kw)
    return results, produced
