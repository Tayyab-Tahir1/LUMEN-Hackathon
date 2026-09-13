"""Stepper wires precursor signals into TickRecord.risk (docs/PLAN.md §6.3, S4)."""

from __future__ import annotations

from datetime import datetime

from lumen_sim.engine.baselines import TallinnLineRotation
from lumen_sim.engine.records import collect_ticks
from lumen_sim.engine.stepper import Stepper
from lumen_sim.risk.state_machine import RiskState, ramp_precursor
from tests.test_stepper import make_city  # existing minimal-city test fixture


def _cyber_stepper(n_ticks: int, trigger_tick: int, lead_ticks: int) -> Stepper:
    city = make_city()
    signals_by_tick = {
        tick: (
            ramp_precursor(
                "security_cyber_indicator", tick, trigger_tick=trigger_tick,
                lead_time_ticks=lead_ticks, baseline_value=0.02, peak_value=0.95,
            ),
        )
        for tick in range(n_ticks)
    }
    return Stepper(
        city=city, hazard_events=(), weather_by_tick=tuple(0.0 for _ in range(n_ticks)),
        start=datetime(2026, 1, 15, 0, 0), risk_signals_by_tick=signals_by_tick,
        risk_hysteresis_ticks=1,
    )


def test_tick_record_risk_field_is_empty_without_a_risk_engine():
    city = make_city()
    stepper = Stepper(
        city=city, hazard_events=(), weather_by_tick=(0.0, 0.0), start=datetime(2026, 1, 15, 0, 0),
    )
    controller = TallinnLineRotation(critical_cell_ids=frozenset())
    ticks = collect_ticks(lambda on_tick: stepper.run(controller, 2, on_tick=on_tick))
    assert all(t.risk == {} for t in ticks)


def test_tick_record_risk_state_escalates_towards_a_cyber_hazard():
    n_ticks, trigger_tick, lead_ticks = 20, 16, 8
    stepper = _cyber_stepper(n_ticks, trigger_tick, lead_ticks)
    controller = TallinnLineRotation(critical_cell_ids=frozenset())
    ticks = collect_ticks(lambda on_tick: stepper.run(controller, n_ticks, on_tick=on_tick))
    states = [t.risk["state"] for t in ticks]
    assert states[0] == float(list(RiskState).index(RiskState.normal))
    assert states[trigger_tick] == float(list(RiskState).index(RiskState.emergency))
    # non-decreasing while the hazard is ramping up towards trigger_tick (no premature de-escalation)
    ramp = states[: trigger_tick + 1]
    assert ramp == sorted(ramp)


def test_tick_record_degraded_mode_flag_is_set_once_cyber_signal_crosses_warning():
    n_ticks, trigger_tick, lead_ticks = 20, 16, 8
    stepper = _cyber_stepper(n_ticks, trigger_tick, lead_ticks)
    controller = TallinnLineRotation(critical_cell_ids=frozenset())
    ticks = collect_ticks(lambda on_tick: stepper.run(controller, n_ticks, on_tick=on_tick))
    assert ticks[0].risk["degraded_mode"] == 0.0
    assert ticks[trigger_tick].risk["degraded_mode"] == 1.0
    assert ticks[trigger_tick].risk["signal:security_cyber_indicator"] > 0.0
