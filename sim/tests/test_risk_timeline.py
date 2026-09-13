"""Per-scenario precursor declarations escalate the risk state machine before the outage hits
(S4-fixes H2)."""

from __future__ import annotations

from lumen_sim.data.loaders import load_city
from lumen_sim.risk.state_machine import RiskState, RiskStateMachine, degraded_mode
from lumen_sim.scenarios.assets import augment_with_synthetic_assets
from lumen_sim.scenarios.base import tallinn_coldsnap
from lumen_sim.scenarios.library import get_preset
from lumen_sim.scenarios.risk_timeline import risk_signals_by_tick

CITY = augment_with_synthetic_assets(load_city("tallinn"))


def test_unknown_scenario_id_has_no_precursors():
    scenario = tallinn_coldsnap(CITY)
    assert risk_signals_by_tick("not_a_real_id", scenario, 4) == {}


def test_coldsnap_reaches_warning_before_the_blackout_tick():
    scenario = tallinn_coldsnap(CITY)
    blackout_tick = scenario.hazard_events[0].trigger_tick
    signals_by_tick = risk_signals_by_tick("tallinn_coldsnap", scenario, blackout_tick + 1)

    machine = RiskStateMachine()
    states = [machine.step(t, signals_by_tick[t]) for t in range(blackout_tick + 1)]

    assert states[0] == RiskState.normal
    escalated_before_blackout = any(s != RiskState.normal for s in states[:blackout_tick])
    assert escalated_before_blackout, states
    assert states[blackout_tick] in (RiskState.readiness, RiskState.emergency)


def test_cyber_scada_signal_drives_degraded_mode_at_and_after_trigger():
    preset = get_preset("cyber_scada")
    scenario = preset.build(CITY)
    trigger_tick = scenario.hazard_events[0].trigger_tick
    signals_by_tick = risk_signals_by_tick("cyber_scada", scenario, trigger_tick + 1)

    assert not degraded_mode(signals_by_tick[0])
    assert degraded_mode(signals_by_tick[trigger_tick])


def test_lviv_strike_signal_present_from_tick_zero_no_notice_event():
    scenario = get_preset("lviv_strike").build(CITY)
    signals_by_tick = risk_signals_by_tick("lviv_strike", scenario, 1)
    assert signals_by_tick[0], "a no-notice hazard (trigger_tick=0) has no room for a lead-up ramp"

    machine = RiskStateMachine()
    state = machine.step(0, signals_by_tick[0])
    assert state == RiskState.emergency, (
        "a live air-raid/drone strike at t=0 must escalate the state machine to Emergency at tick "
        f"0, not stay at {state} -- regression: `ramp_precursor` used to fall back to the baseline "
        "value forever whenever lead_time_ticks was clamped to 0"
    )
