"""Hazard events and restoration curves: how a scenario's outage affects cell energisation.

A `HazardEvent` only ever *removes* cells from the base energised set; restoration only ever gives
back what that same event took away, following one of three documented curves (step, linear,
staged-by-district). `energised_cells_at_tick` combines every event's effect for a scenario, so a
cell held down by one event stays down even if another event alone would have restored it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class RestorationCurve(StrEnum):
    STEP = "step"
    LINEAR = "linear"
    STAGED = "staged"


@dataclass(frozen=True)
class HazardEvent:
    """One outage-causing event affecting a fixed set of cells from `trigger_tick`.

    `stages` (STAGED only) is an ordered tuple of cell-id groups; group `i` comes back online at
    `restoration_start_tick + i * stage_ticks` (e.g. district-by-district black start).
    """

    trigger_tick: int
    affected_cell_ids: frozenset[str]
    curve: RestorationCurve
    restoration_start_tick: int
    restoration_duration_ticks: int = 0
    stages: tuple[frozenset[str], ...] = field(default_factory=tuple)
    stage_ticks: int = 0


def _restored_subset(event: HazardEvent, tick: int) -> frozenset[str]:
    """Cells from `event.affected_cell_ids` that are back online by `tick`."""
    if tick < event.restoration_start_tick:
        return frozenset()

    if event.curve is RestorationCurve.STEP:
        return event.affected_cell_ids

    if event.curve is RestorationCurve.LINEAR:
        if event.restoration_duration_ticks <= 0:
            return event.affected_cell_ids
        elapsed = tick - event.restoration_start_tick
        fraction = min(1.0, elapsed / event.restoration_duration_ticks)
        ordered = sorted(event.affected_cell_ids)
        restored_count = int(fraction * len(ordered))
        return frozenset(ordered[:restored_count])

    # STAGED
    if event.stage_ticks <= 0 or not event.stages:
        return event.affected_cell_ids
    elapsed = tick - event.restoration_start_tick
    stages_restored = elapsed // event.stage_ticks
    restored: set[str] = set()
    for stage in event.stages[:stages_restored]:
        restored |= stage
    return frozenset(restored)


def energised_cells_at_tick(
    tick: int, base_energised: frozenset[str], events: tuple[HazardEvent, ...]
) -> frozenset[str]:
    """The set of cells actually energised at `tick`, applying every active hazard event."""
    down: set[str] = set()
    for event in events:
        if tick < event.trigger_tick:
            continue
        restored = _restored_subset(event, tick)
        down |= event.affected_cell_ids - restored
    return base_energised - down
