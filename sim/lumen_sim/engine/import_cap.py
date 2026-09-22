"""Stepper-side enforcement of the city-wide grid import cap, for every controller.

Before S3's follow-up the Stepper treated every energised, un-cut cell as fully grid-served, so a
controller that shed too little (Valencia sheds nothing; Tallinn rotation stops at 200 MW) silently
imported past the cap and reported less unserved energy than it could physically have delivered.
Now, when grid-served demand still exceeds the cap after the controller's own cuts, the Stepper sheds
it in fixed order -- T4 comfort, T4 essential, T3 comfort, T3 essential, ... up to T0 -- pro rata
across cells within each layer, until the cap holds. The order matches the executor's tier weights,
so the Stepper's emergency shedding and the optimiser agree on what goes first.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from lumen_sim.domain import SHED_ORDER, Tier
from lumen_sim.engine.dispatch import CellDispatchResult, TierDispatch

logger = logging.getLogger(__name__)
SHED_TOLERANCE_KW = 1e-9  # below this the cap counts as held and nothing is shed
_TOL_KW = SHED_TOLERANCE_KW
_COMFORT, _ESSENTIAL = 1, 0


@dataclass(frozen=True)
class ImportCapOutcome:
    results: dict[str, CellDispatchResult]
    shed_kw: float


def enforce_import_cap(
    results: dict[str, CellDispatchResult],
    grid_tiers_by_cell: dict[str, frozenset[Tier]],
    cap_kw: float | None,
) -> ImportCapOutcome:
    """Sheds grid-served load until total grid draw is within `cap_kw`.

    `grid_tiers_by_cell` names, for each grid-connected cell, which tiers the grid is serving there
    (all of them for a normal cell; only the exempt tiers for a tier-exempt rotation cut, whose other
    tiers are DER-served and do not touch the cap).
    """
    draw_kw = sum(results[cell].grid_kw for cell in grid_tiers_by_cell)
    if cap_kw is None or draw_kw - cap_kw <= _TOL_KW:
        return ImportCapOutcome(dict(results), 0.0)

    excess_kw = draw_kw - cap_kw
    served = {
        cell: {
            tier: [results[cell].dispatch_by_tier[tier].essential_served_kw,
                   results[cell].dispatch_by_tier[tier].comfort_served_kw]
            for tier in tiers
        }
        for cell, tiers in grid_tiers_by_cell.items()
    }
    for tier in SHED_ORDER:
        for phase in (_COMFORT, _ESSENTIAL):
            cells = [cell for cell in served if tier in served[cell]]
            layer_kw = sum(served[cell][tier][phase] for cell in cells)
            if layer_kw <= _TOL_KW:
                continue
            cut_kw = min(excess_kw, layer_kw)
            keep = 1.0 - cut_kw / layer_kw
            for cell in cells:
                served[cell][tier][phase] *= keep
            excess_kw -= cut_kw
            if excess_kw <= _TOL_KW:
                break
        if excess_kw <= _TOL_KW:
            break

    shed_kw = (draw_kw - cap_kw) - max(0.0, excess_kw)
    updated = dict(results)
    for cell, by_tier in served.items():
        updated[cell] = _with_served(results[cell], by_tier)
    return ImportCapOutcome(updated, shed_kw)


def _with_served(result: CellDispatchResult, served: dict[Tier, list[float]]) -> CellDispatchResult:
    dispatch = dict(result.dispatch_by_tier)
    cut_total = 0.0
    for tier, (essential_kw, comfort_kw) in served.items():
        old = dispatch[tier]
        cut_e = old.essential_served_kw - essential_kw
        cut_c = old.comfort_served_kw - comfort_kw
        cut_total += cut_e + cut_c
        dispatch[tier] = TierDispatch(
            essential_kw, old.essential_shed_kw + cut_e, comfort_kw, old.comfort_shed_kw + cut_c
        )
    return CellDispatchResult(dispatch, grid_kw=result.grid_kw - cut_total, der_kw=result.der_kw)
