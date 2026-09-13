"""Risk state machine transitions, hysteresis, degraded mode and precursor lead time."""

from __future__ import annotations

from lumen_sim.engine.clock import TICK_HOURS
from lumen_sim.risk.signals import Severity, make_signal
from lumen_sim.risk.state_machine import RiskState, RiskStateMachine, degraded_mode, ramp_precursor


def test_escalation_is_immediate():
    sm = RiskStateMachine(hysteresis_ticks=4)
    assert sm.state == RiskState.normal
    sm.step(0, (make_signal("grid_frequency_hz", 0.5),))  # emergency-band value
    assert sm.state == RiskState.emergency
    assert sm.transitions[-1].from_state == RiskState.normal
    assert sm.transitions[-1].to_state == RiskState.emergency


def test_deescalation_requires_hysteresis_and_steps_down_one_level_at_a_time():
    sm = RiskStateMachine(hysteresis_ticks=3)
    sm.step(0, (make_signal("reserve_margin_pct", 1.0),))  # emergency
    assert sm.state == RiskState.emergency
    # signals clear immediately -- emergency must pass through restoration first
    for tick in range(1, 3):
        sm.step(tick, ())
        assert sm.state == RiskState.emergency  # not enough clear ticks yet
    sm.step(3, ())
    assert sm.state == RiskState.restoration
    for tick in range(4, 6):
        sm.step(tick, ())
        assert sm.state == RiskState.restoration
    sm.step(6, ())
    assert sm.state == RiskState.normal


def test_deescalation_from_watch_warning_readiness_steps_down_one_level():
    sm = RiskStateMachine(hysteresis_ticks=2)
    sm.step(0, (make_signal("reserve_margin_pct", 4.0),))  # readiness band
    assert sm.state == RiskState.readiness
    sm.step(1, (make_signal("reserve_margin_pct", 25.0),))  # clear -> normal-band value
    assert sm.state == RiskState.readiness  # 1 clear tick, not enough
    sm.step(2, (make_signal("reserve_margin_pct", 25.0),))
    assert sm.state == RiskState.warning  # stepped down exactly one level
    sm.step(3, (make_signal("reserve_margin_pct", 25.0),))
    sm.step(4, (make_signal("reserve_margin_pct", 25.0),))
    assert sm.state == RiskState.watch


def test_reescalation_during_restoration_jumps_back_up_immediately():
    sm = RiskStateMachine(hysteresis_ticks=2)
    sm.step(0, (make_signal("reserve_margin_pct", 1.0),))  # emergency
    sm.step(1, ())
    sm.step(2, ())
    assert sm.state == RiskState.restoration
    sm.step(3, (make_signal("reserve_margin_pct", 3.0),))  # readiness band again, mid-restoration
    assert sm.state == RiskState.readiness


def test_stable_state_does_not_flicker():
    sm = RiskStateMachine(hysteresis_ticks=2)
    sm.step(0, (make_signal("reserve_margin_pct", 4.0),))
    assert sm.state == RiskState.readiness
    for tick in range(1, 5):
        sm.step(tick, (make_signal("reserve_margin_pct", 4.0),))
        assert sm.state == RiskState.readiness


def test_transition_log_records_triggering_signals():
    sm = RiskStateMachine()
    sm.step(0, (make_signal("grid_frequency_hz", 0.5), make_signal("reserve_margin_pct", 20.0)))
    assert sm.transitions[-1].triggering_signal_ids == ("grid_frequency_hz",)


def test_cyber_signal_triggers_degraded_mode():
    quiet = (make_signal("security_cyber_indicator", 0.05),)
    attack = (make_signal("security_cyber_indicator", 0.75),)
    assert degraded_mode(quiet) is False
    assert degraded_mode(attack) is True


def test_degraded_mode_ignores_non_security_signals():
    signals = (make_signal("grid_frequency_hz", 0.5),)
    assert degraded_mode(signals) is False


def test_ramp_precursor_escalates_state_before_trigger_tick():
    """A cold-snap-style ramp must escalate the state machine strictly before the hazard's
    trigger tick -- that is the entire point of forecast lead time."""
    trigger_tick = 200
    lead_ticks = 96  # 24h at 15-min ticks
    sm = RiskStateMachine(hysteresis_ticks=1)
    escalated_tick = None
    for tick in range(trigger_tick - lead_ticks, trigger_tick + 1):
        signal = ramp_precursor(
            "weather_cold_snap_c", tick, trigger_tick=trigger_tick, lead_time_ticks=lead_ticks,
            baseline_value=0.0, peak_value=-25.0,
        )
        sm.step(tick, (signal,))
        if escalated_tick is None and sm.state != RiskState.normal:
            escalated_tick = tick
    assert escalated_tick is not None
    assert escalated_tick < trigger_tick


def test_ramp_precursor_lead_time_shrinks_towards_trigger():
    trigger_tick = 100
    early = ramp_precursor(
        "weather_cold_snap_c", 10, trigger_tick=trigger_tick, lead_time_ticks=96,
        baseline_value=0.0, peak_value=-25.0,
    )
    late = ramp_precursor(
        "weather_cold_snap_c", 90, trigger_tick=trigger_tick, lead_time_ticks=96,
        baseline_value=0.0, peak_value=-25.0,
    )
    assert early.lead_time_h > late.lead_time_h
    assert late.lead_time_h == (trigger_tick - 90) * TICK_HOURS


def test_ramp_precursor_zero_lead_time_is_a_step_function_at_trigger():
    """A no-notice hazard (lead_time_ticks=0, e.g. `lviv_strike`'s trigger_tick=0) has no room to
    ramp -- the signal must be baseline strictly before the trigger and peak from the trigger tick
    onward, not stuck at baseline forever (regression: the `or lead_time_ticks <= 0` branch used to
    short-circuit to baseline even at/after the trigger tick)."""
    trigger_tick = 0
    before = ramp_precursor(
        "security_air_raid_drone", -1, trigger_tick=trigger_tick, lead_time_ticks=0,
        baseline_value=0.05, peak_value=1.0,
    )
    at = ramp_precursor(
        "security_air_raid_drone", 0, trigger_tick=trigger_tick, lead_time_ticks=0,
        baseline_value=0.05, peak_value=1.0,
    )
    after = ramp_precursor(
        "security_air_raid_drone", 5, trigger_tick=trigger_tick, lead_time_ticks=0,
        baseline_value=0.05, peak_value=1.0,
    )
    assert before.value == 0.05
    assert at.value == 1.0
    assert after.value == 1.0
    assert at.severity() == Severity.EMERGENCY


def test_ramp_precursor_cyber_signal_flips_degraded_mode_only_after_warning_crossed():
    trigger_tick = 50
    lead_ticks = 20
    crossed = False
    for tick in range(trigger_tick - lead_ticks, trigger_tick + 1):
        signal = ramp_precursor(
            "security_cyber_indicator", tick, trigger_tick=trigger_tick, lead_time_ticks=lead_ticks,
            baseline_value=0.02, peak_value=0.95,
        )
        is_degraded = degraded_mode((signal,))
        if is_degraded:
            crossed = True
        elif crossed:
            raise AssertionError("degraded mode flapped back off before the hazard's trigger tick")
    assert crossed
