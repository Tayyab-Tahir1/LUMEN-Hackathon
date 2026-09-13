"""Risk state machine: Normal -> Watch -> Warning -> Readiness -> Emergency -> Restoration
(docs/PLAN.md §6.3). Escalation on a worsening signal is immediate; de-escalation requires
`hysteresis_ticks` consecutive clear ticks and steps down one level at a time, so a single quiet
tick after an attack does not flip the city back to Normal. `Emergency` always drains through
`Restoration` before reaching `Normal` -- recovery is a distinct, loggable phase, not silence.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from lumen_sim.engine.clock import TICK_HOURS
from lumen_sim.risk.signals import PrecursorSignal, Severity, make_signal


class RiskState(StrEnum):
    normal = "normal"
    watch = "watch"
    warning = "warning"
    readiness = "readiness"
    emergency = "emergency"
    restoration = "restoration"


# Escalation rank: how far up the ladder each state sits. `restoration` ranks with `normal` (0) so
# that any signal above Normal severity re-escalates immediately out of restoration (docs/PLAN.md
# §6.3's "Restoration" phase is a recovery lull, not a safe floor).
_RANK: dict[RiskState, int] = {
    RiskState.normal: 0,
    RiskState.watch: 1,
    RiskState.warning: 2,
    RiskState.readiness: 3,
    RiskState.emergency: 4,
    RiskState.restoration: 0,
}

_SEVERITY_TO_STATE: dict[Severity, RiskState] = {
    Severity.NORMAL: RiskState.normal,
    Severity.WATCH: RiskState.watch,
    Severity.WARNING: RiskState.warning,
    Severity.READINESS: RiskState.readiness,
    Severity.EMERGENCY: RiskState.emergency,
}

# One-level step-down ladder for de-escalation from watch/warning/readiness. `emergency` is
# handled separately (it always steps to `restoration` first); `restoration` steps to `normal`.
_STEP_DOWN: dict[RiskState, RiskState] = {
    RiskState.watch: RiskState.normal,
    RiskState.warning: RiskState.watch,
    RiskState.readiness: RiskState.warning,
}


@dataclass(frozen=True)
class TransitionRecord:
    tick: int
    from_state: RiskState
    to_state: RiskState
    triggering_signal_ids: tuple[str, ...]


@dataclass
class RiskStateMachine:
    """Steps one tick at a time; `.transitions` is the full audit log (docs/PLAN.md §6.3:
    "each transition logged with the triggering signal")."""

    hysteresis_ticks: int = 4
    state: RiskState = RiskState.normal
    transitions: list[TransitionRecord] = field(default_factory=list)
    _clear_ticks: int = field(default=0, init=False, repr=False)

    def _record(self, tick: int, to_state: RiskState, triggering: tuple[str, ...]) -> None:
        if to_state == self.state:
            return
        self.transitions.append(TransitionRecord(tick, self.state, to_state, triggering))
        self.state = to_state

    def step(self, tick: int, signals: tuple[PrecursorSignal, ...]) -> RiskState:
        worst = max((s.severity() for s in signals), default=Severity.NORMAL)
        target = _SEVERITY_TO_STATE[worst]
        triggering = (
            tuple(sorted(s.id for s in signals if s.severity() == worst))
            if worst != Severity.NORMAL else ()
        )

        if _RANK[target] > _RANK[self.state]:
            self._clear_ticks = 0
            self._record(tick, target, triggering)
            return self.state

        if _RANK[target] < _RANK[self.state]:
            self._clear_ticks += 1
            if self._clear_ticks < self.hysteresis_ticks:
                return self.state
            self._clear_ticks = 0
            if self.state == RiskState.emergency:
                self._record(tick, RiskState.restoration, triggering)
            elif self.state == RiskState.restoration:
                self._record(tick, RiskState.normal, triggering)
            else:
                self._record(tick, _STEP_DOWN[self.state], triggering)
            return self.state

        # target's rank equals the current state's rank: stable (including restoration holding
        # while signals stay clear, since both rank 0) -- but restoration must still keep counting
        # clear ticks towards normal.
        if self.state == RiskState.restoration:
            self._clear_ticks += 1
            if self._clear_ticks >= self.hysteresis_ticks:
                self._clear_ticks = 0
                self._record(tick, RiskState.normal, triggering)
        else:
            self._clear_ticks = 0
        return self.state


def degraded_mode(signals: tuple[PrecursorSignal, ...]) -> bool:
    """True iff a cyber-family security signal is at Warning severity or worse.

    A caller wires this into `DegradedController` (`engine/degraded.py`) by mapping the affected
    substations/cells to `scada_lost_cell_ids` when this is True, e.g.:

        if degraded_mode(active_signals):
            controller = DegradedController(inner, scada_lost_cell_ids=affected_cell_ids)
        else:
            controller = inner

    This module does not import `engine.degraded` itself -- which cells are "affected" is a
    scenario-authoring decision (which substations a cyber event targets), not a risk-engine one.
    """
    return any(
        s.family == "security" and s.id.startswith("security_cyber") and s.severity() >= Severity.WARNING
        for s in signals
    )


def ramp_precursor(
    signal_id: str,
    tick: int,
    *,
    trigger_tick: int,
    lead_time_ticks: int,
    baseline_value: float,
    peak_value: float,
) -> PrecursorSignal:
    """One tick's precursor signal for a hazard with `lead_time_ticks` of forecast warning.

    Ramps linearly from `baseline_value` at `tick <= trigger_tick - lead_time_ticks` to
    `peak_value` at `tick >= trigger_tick` (held at peak beyond it). This is how a `HazardEvent`
    gets a forecastable precursor: a cold-snap hazard's `weather_cold_snap_c` signal ramps down to
    the hazard's actual temperature over the lead window; a cyber hazard's
    `security_cyber_indicator` ramps up to its attack value. `lead_time_h` on the returned signal
    is the actual remaining time to `trigger_tick` from `tick`, not the window's nominal length.
    """
    start_tick = trigger_tick - lead_time_ticks
    if tick >= trigger_tick:
        # Always peak at/after the trigger, even with zero lead time (a no-notice event has no
        # ramp -- it's a step function, not "forever baseline").
        value = peak_value
    elif lead_time_ticks <= 0 or tick <= start_tick:
        value = baseline_value
    else:
        fraction = (tick - start_tick) / lead_time_ticks
        value = baseline_value + fraction * (peak_value - baseline_value)
    lead_time_h = max(0, trigger_tick - tick) * TICK_HOURS
    return make_signal(signal_id, value, lead_time_h=lead_time_h)
