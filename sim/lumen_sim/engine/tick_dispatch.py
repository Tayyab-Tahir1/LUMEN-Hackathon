"""One tick's physical dispatch: which DER reaches which load, under the controller's islanding mode.

This is the central modelling assumption of the comparison (docs/ENGINE.md, docs/MODEL.md §9).
Back-feeding a de-energised public feeder needs a grid-forming controller, protection coordination
and the DSO's permission. Current practice has none of them: a hospital genset feeds its own site
through its transfer switch, a diesel hub its own building, and rotation schemes do not island at
all. So an `Actions` with `islanding_mode="site_local"` (every baseline, and Lumen's heuristic
fallback) gets `site_local.site_local_dispatch`: each asset serves only its host load and no island
forms. Coordinated islanding -- the exact min-cost-flow island executor with energised transit,
gated by a grid-forming source per island -- is the capability Lumen adds, and only a controller
emitting `islanding_mode="coordinated"` gets it.

Either way the grid-served remainder is then held to the city-wide import cap (`import_cap.py`).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from lumen_sim.data.synth_loads import TierDemand
from lumen_sim.domain import FeederEdge, Tier
from lumen_sim.engine.der_sources import (
    DerKind,
    DerSource,
    attribute_production,
    attribute_production_by_kind,
    capacity_by_cell,
    capacity_by_cell_kind,
)
from lumen_sim.engine.dispatch import CellDispatchResult, allocate_cell, allocate_cell_partial_grid
from lumen_sim.engine.import_cap import enforce_import_cap
from lumen_sim.engine.islands import (
    DispatchIsland,
    allocate_island,
    compute_dispatch_islands,
    island_edges,
)
from lumen_sim.engine.scheduler import EXEMPT_TIERS
from lumen_sim.engine.site_local import HostLoad, site_local_dispatch
from lumen_sim.engine.state import Actions

logger = logging.getLogger(__name__)

# Sources that can set an island's voltage and frequency. PV inverters are grid-following.
GRID_FORMING_KINDS: frozenset[DerKind] = frozenset({DerKind.genset, DerKind.storage})


@dataclass(frozen=True)
class TickDispatch:
    results: dict[str, CellDispatchResult]
    produced_by_asset: dict[str, float]
    islands: tuple[DispatchIsland, ...]  # empty in site-local mode
    import_cap_shed_kw: float


def island_has_grid_former(island: DispatchIsland, sources: tuple[DerSource, ...]) -> bool:
    """A transit cell ties the island to a live feeder, which sets the reference; otherwise a
    committed genset or a discharging pack inside the island's dark cells must."""
    if island.transit:
        return True
    return any(
        s.cell_id in island.dark and s.kind in GRID_FORMING_KINDS and s.offered_kw > 0 for s in sources
    )


def dispatch_tick(
    *,
    all_cell_ids: frozenset[str],
    edges: tuple[FeederEdge, ...],
    damaged_edges: frozenset[frozenset[str]],
    demand_by_cell: dict[str, dict[Tier, TierDemand]],
    hazard_energised: frozenset[str],
    actions: Actions,
    sources: tuple[DerSource, ...],
    host_loads: dict[str, HostLoad],
    host_by_asset: dict[str, str],
    grid_import_cap_kw: float | None,
    tick: int,
) -> TickDispatch:
    hazard_down = all_cell_ids - hazard_energised
    if actions.tier_exempt:
        fully_down = hazard_down
        tier_exempt_cells = actions.forced_off_cells - hazard_down
    else:
        fully_down = hazard_down | actions.forced_off_cells
        tier_exempt_cells = frozenset()

    results = {
        cell_id: allocate_cell(demand, grid_available=True, der_capacity_kw=0.0)
        for cell_id, demand in demand_by_cell.items()
        if cell_id not in fully_down and cell_id not in tier_exempt_cells
    }
    if actions.islanding_mode == "coordinated":
        der_results, produced, islands = _coordinated(
            all_cell_ids, edges, damaged_edges, demand_by_cell, fully_down, tier_exempt_cells, sources
        )
    else:
        der_tiers = {cell_id: frozenset(Tier) for cell_id in fully_down}
        der_tiers.update({cell_id: frozenset(Tier) - EXEMPT_TIERS for cell_id in tier_exempt_cells})
        der_results, produced = site_local_dispatch(
            demand_by_cell, der_tiers, host_loads, host_by_asset, sources
        )
        islands = ()
    results.update(der_results)

    grid_tiers = {cid: frozenset(Tier) for cid in all_cell_ids - fully_down - tier_exempt_cells}
    grid_tiers.update({cid: EXEMPT_TIERS for cid in tier_exempt_cells})
    capped = enforce_import_cap(results, grid_tiers, grid_import_cap_kw)
    if capped.shed_kw > 0:
        logger.info(
            "tick %d: grid draw exceeded the %.0f kW import cap; Stepper shed %.0f kW (T4 up)",
            tick, grid_import_cap_kw, capped.shed_kw,
        )
    return TickDispatch(capped.results, produced, islands, capped.shed_kw)


def _coordinated(all_cell_ids, edges, damaged_edges, demand_by_cell, fully_down, tier_exempt_cells, sources):
    """Tier-exempt cuts draw on their own cell's DER; dark cells pool DER across dispatch islands."""
    results: dict[str, CellDispatchResult] = {}
    capacity = capacity_by_cell(sources)
    produced_by_cell: dict[str, float] = {}
    for cell_id in tier_exempt_cells:
        results[cell_id] = allocate_cell_partial_grid(
            demand_by_cell[cell_id], EXEMPT_TIERS, der_capacity_kw=capacity.get(cell_id, 0.0)
        )
        produced_by_cell[cell_id] = results[cell_id].der_kw
    produced = attribute_production(produced_by_cell, sources)

    capacity_by_kind = capacity_by_cell_kind(sources)
    islands = compute_dispatch_islands(all_cell_ids, edges, fully_down, damaged_edges)
    produced_by_kind: dict[tuple[str, str], float] = {}
    for island in islands:
        cells = sorted(island.dark | island.transit)
        formed = island_has_grid_former(island, sources)
        der_capacity = {cid: capacity_by_kind.get(cid, {}) for cid in island.dark} if formed else {}
        island_result = allocate_island(
            cells, demand_by_cell, der_capacity, island_edges(cells, edges, damaged_edges),
            transit_cells=island.transit,
        )
        results.update(island_result.cell_results)
        for key, kw in island_result.der_produced_by_cell_kind.items():
            produced_by_kind[key] = produced_by_kind.get(key, 0.0) + kw
    produced.update(attribute_production_by_kind(produced_by_kind, sources))
    return results, produced, islands
