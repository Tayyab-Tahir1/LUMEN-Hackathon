"""Degraded-mode controller: when SCADA/telemetry is lost for a cell, the operator can no longer
send it fresh breaker or dispatch commands, so it must hold its last known state exactly (rather
than defaulting to fully-on, fully-off, or any newly-computed value) until telemetry returns.
Cells with working telemetry still get a live rule-based decision.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class DegradedDecision:
    forced_off_cells: frozenset[str]
    der_capacity_by_cell: dict[str, float]
    stale_cell_ids: frozenset[str]


@dataclass(frozen=True)
class DegradedController:
    """`scada_lost_cell_ids` are the cells with no live telemetry/control this tick."""

    scada_lost_cell_ids: frozenset[str]

    def decide(
        self,
        cell_ids: Iterable[str],
        previous_forced_off_cells: frozenset[str],
        previous_der_capacity_by_cell: dict[str, float],
        max_der_capacity_by_cell: dict[str, float],
    ) -> DegradedDecision:
        forced_off: set[str] = set()
        der_capacity: dict[str, float] = {}
        for cell_id in cell_ids:
            if cell_id in self.scada_lost_cell_ids:
                # stale: hold exactly what was last known, issue no new action.
                if cell_id in previous_forced_off_cells:
                    forced_off.add(cell_id)
                der_capacity[cell_id] = previous_der_capacity_by_cell.get(cell_id, 0.0)
            else:
                # healthy: rule-based priority stack -- make all available DER usable, no
                # proactive forced shedding beyond whatever hazard state already applies.
                der_capacity[cell_id] = max_der_capacity_by_cell.get(cell_id, 0.0)
        return DegradedDecision(frozenset(forced_off), der_capacity, self.scada_lost_cell_ids)
