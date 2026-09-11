"""Restoration sequencing after a hazard: black-start order by tier, staggered EV recharge.

When grid comes back, every de-energised EV wants to recharge at once -- a rebound peak that can
re-trip the just-restored feeder. `staggered_recharge_kw` caps how much new recharge power can be
committed in a single tick city-wide, so the fleet ramps back up gradually instead of in one step.
"""

from __future__ import annotations

from dataclasses import dataclass

from lumen_sim.domain import Tier

_CRITICAL_TIERS: frozenset[Tier] = frozenset({Tier.T0D, Tier.T0})


@dataclass(frozen=True)
class RestorationSequencer:
    """`recharge_cap_kw` bounds total newly-committed EV recharge power per tick, city-wide."""

    recharge_cap_kw: float

    def restoration_order(self, cell_tiers: dict[str, frozenset[Tier]]) -> tuple[str, ...]:
        """Cells hosting a T0-D/T0 site restore first; ties break on cell id for determinism."""
        return tuple(
            sorted(
                cell_tiers,
                key=lambda cell_id: (
                    0 if cell_tiers[cell_id] & _CRITICAL_TIERS else 1,
                    cell_id,
                ),
            )
        )

    def staggered_recharge_kw(
        self, requested_kw_by_cell: dict[str, float], cell_tiers: dict[str, frozenset[Tier]]
    ) -> dict[str, float]:
        """Grants requested recharge power up to `recharge_cap_kw`, filling T0-D/T0 cells first
        (H4: cell id alone is not a priority signal -- a critical cell must not wait behind an
        arbitrarily-lower-numbered non-critical one); cell id only breaks ties within a tier band.
        """
        granted: dict[str, float] = {}
        remaining = max(0.0, self.recharge_cap_kw)
        ordered = sorted(
            requested_kw_by_cell,
            key=lambda cid: (0 if cell_tiers.get(cid, frozenset()) & _CRITICAL_TIERS else 1, cid),
        )
        for cell_id in ordered:
            requested = requested_kw_by_cell[cell_id]
            grant = min(requested, remaining)
            granted[cell_id] = grant
            remaining -= grant
        return granted
