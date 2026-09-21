"""Derives the real rotating-outage on/reduced/off history for one hashed cell-group
(`Cell.group_id`) from a run's own computed per-tick served/shed data (docs/API.md "Rotation
timetable") -- honest for whichever controller actually produced the ticks.

S8 bug fix (Opus review HIGH #6): this used to derive group state from `TickRecord.
forced_off_cell_ids` (an echo of the controller's own `Actions.forced_off_cells`), which is wrong
two ways: (1) `lumen_milp` never sets `forced_off_cells` at all -- it sheds per cell/tier directly,
so a MILP-run schedule always read "on" regardless of real shedding; (2) a `tier_exempt` cell
(Lviv's `lviv_groups_diesel`) can have its T3/T4 shed while T0/T0-D/T1 stay served, which
`forced_off_cell_ids` still listed as fully off, misreporting a partially-served cell as dark. Both
are fixed by deriving state from `TickRecord.cells` (`CellTierRecord`'s real served/shed kW),
which is honest for every controller and needs no controller-specific interpretation at all.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from lumen_sim.engine.records import TickRecord

# A group is reported "off" once more than half its cells are individually fully dark this tick,
# and "reduced" once more than half are impacted at all (dark or partially curtailed) without a
# majority being fully dark -- same majority-of-cells convention as before, now applied to real
# per-cell served/shed state instead of a controller's self-report.
MAJORITY_OFF_THRESHOLD = 0.5

CellState = Literal["on", "reduced", "off"]


@dataclass(frozen=True)
class ScheduleBlock:
    start_tick: int
    start_time: datetime
    end_tick: int
    end_time: datetime
    state: CellState
    fraction_off_at_start: float


def _cell_totals(tick: TickRecord, cell_ids: frozenset[str]) -> dict[str, tuple[float, float]]:
    served: dict[str, float] = dict.fromkeys(cell_ids, 0.0)
    shed: dict[str, float] = dict.fromkeys(cell_ids, 0.0)
    for row in tick.cells:
        if row.cell_id not in cell_ids:
            continue
        served[row.cell_id] += row.essential_served_kw + row.comfort_served_kw
        shed[row.cell_id] += row.essential_shed_kw + row.comfort_shed_kw
    return {cid: (served[cid], shed[cid]) for cid in cell_ids}


def _cell_state(served_kw: float, shed_kw: float) -> CellState:
    if shed_kw <= 0.0:
        return "on"
    if served_kw <= 0.0:
        return "off"
    return "reduced"


def _group_state(tick: TickRecord, cell_ids: frozenset[str]) -> tuple[CellState, float]:
    totals = _cell_totals(tick, cell_ids)
    cell_states = [_cell_state(served, shed) for served, shed in totals.values()]
    fraction_off = sum(1 for s in cell_states if s == "off") / len(cell_states)
    fraction_impacted = sum(1 for s in cell_states if s != "on") / len(cell_states)
    if fraction_off > MAJORITY_OFF_THRESHOLD:
        return "off", fraction_off
    if fraction_impacted > MAJORITY_OFF_THRESHOLD:
        return "reduced", fraction_off
    return "on", fraction_off


def group_schedule_blocks(ticks: list[TickRecord], cell_ids: frozenset[str]) -> list[ScheduleBlock]:
    """Compresses each tick's per-group on/reduced/off state into contiguous blocks. `[]` for an
    empty `cell_ids` (unknown/empty group) or an empty tick history (nothing computed yet)."""
    if not cell_ids or not ticks:
        return []

    blocks: list[ScheduleBlock] = []
    block_start = ticks[0]
    block_state, block_fraction = _group_state(block_start, cell_ids)
    previous = block_start

    for tick in ticks[1:]:
        state, _fraction = _group_state(tick, cell_ids)
        if state != block_state:
            blocks.append(
                ScheduleBlock(
                    start_tick=block_start.tick, start_time=block_start.timestamp,
                    end_tick=previous.tick, end_time=previous.timestamp,
                    state=block_state, fraction_off_at_start=block_fraction,
                )
            )
            block_start, block_state, block_fraction = tick, state, _fraction
        previous = tick

    blocks.append(
        ScheduleBlock(
            start_tick=block_start.tick, start_time=block_start.timestamp,
            end_tick=previous.tick, end_time=previous.timestamp,
            state=block_state, fraction_off_at_start=block_fraction,
        )
    )
    return blocks
