"""Lviv-style rotating outage scheduler: N of the 6x2 groups off at a time, fair over the horizon.

T0-D/T0/T1/T2 sites stay on the grid even in an "off" group (Estonian/Ukrainian practice keeps
critical loads on a priority feeder rather than cutting them with the rotation); only T3/T4 demand
is actually curtailed by rotation. `apply_exemptions` performs that split so the engine can grid-
serve the exempt share and shed/DER-serve the rest like any other de-energised demand.
"""

from __future__ import annotations

from dataclasses import dataclass

from lumen_sim.domain import Tier

EXEMPT_TIERS: frozenset[Tier] = frozenset({Tier.T0D, Tier.T0, Tier.T1, Tier.T2})


@dataclass(frozen=True)
class RotatingScheduler:
    """Rotates which `n_groups_off` of `group_ids` are off, `block_ticks` ticks per rotation.

    A pure round-robin offset (advancing by `n_groups_off` group-slots each block) guarantees
    every group gets an equal share of off-blocks over a full cycle (exactly equal when
    `n_groups_off` and `len(group_ids)` share no leftover remainder across the cycle; within one
    slot otherwise), and never puts more than `n_groups_off` groups off at once.
    """

    group_ids: tuple[str, ...]
    n_groups_off: int
    block_ticks: int

    def groups_off_at_tick(self, tick: int) -> frozenset[str]:
        n = len(self.group_ids)
        if n == 0 or self.n_groups_off <= 0 or self.block_ticks <= 0:
            return frozenset()
        block_index = tick // self.block_ticks
        offset = (block_index * self.n_groups_off) % n
        count = min(self.n_groups_off, n)
        return frozenset(self.group_ids[(offset + i) % n] for i in range(count))

    def cells_to_shed(self, tick: int, cell_group_id: dict[str, str]) -> frozenset[str]:
        """Cells whose Lviv-style group is off at `tick`."""
        off_groups = self.groups_off_at_tick(tick)
        return frozenset(cell_id for cell_id, group_id in cell_group_id.items() if group_id in off_groups)

    def apply_exemptions(
        self, demand_by_tier: dict[Tier, float]
    ) -> tuple[dict[Tier, float], dict[Tier, float]]:
        """Splits a cell's demand into (kept-on-grid exempt tiers, rotation-cut sheddable tiers)."""
        exempt = {tier: (v if tier in EXEMPT_TIERS else 0.0) for tier, v in demand_by_tier.items()}
        cut = {tier: (v if tier not in EXEMPT_TIERS else 0.0) for tier, v in demand_by_tier.items()}
        return exempt, cut
