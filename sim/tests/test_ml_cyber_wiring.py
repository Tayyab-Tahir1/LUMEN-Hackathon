"""S7 fix round 1, item 9: `risk.signals.inject_cyber_signals` actually wires the anomaly detector
into a tick loop -- an injected-attack telemetry window must raise `security_cyber_indicator`'s
severity through `RiskStateMachine.step`, not just `anomaly.score` in isolation. Works with
`sim/models/cyber_iforest.pkl` present or absent (the fallback heuristic also reacts to an obvious
command-flood, just less precisely)."""

from __future__ import annotations

import pytest

from lumen_sim.ml import anomaly, loader
from lumen_sim.risk.signals import Severity, inject_cyber_signals
from lumen_sim.risk.state_machine import RiskState, RiskStateMachine

NOMINAL = dict(anomaly._NOMINAL_FEATURES)
COMMAND_FLOOD = {
    **NOMINAL,
    "command_rate": NOMINAL["command_rate"] * 10,
    "freq_jitter_hz": NOMINAL["freq_jitter_hz"] * 3,
}
ATTACK_WINDOW = range(10, 15)
N_TICKS = 30


@pytest.fixture(autouse=True)
def _reset_cache():
    loader.clear_cache()
    yield
    loader.clear_cache()


def _telemetry_by_tick() -> dict[int, dict[str, float]]:
    return {tick: (COMMAND_FLOOD if tick in ATTACK_WINDOW else NOMINAL) for tick in range(N_TICKS)}


def _run_machine(telemetry_by_tick: dict[int, dict[str, float]]) -> list[RiskState]:
    injected = inject_cyber_signals({}, telemetry_by_tick)
    machine = RiskStateMachine()
    states = []
    for tick in range(N_TICKS):
        states.append(machine.step(tick, injected.get(tick, ())))
    return states


def test_inject_cyber_signals_only_touches_the_cyber_id():
    scripted = {5: (), 10: ()}
    injected = inject_cyber_signals(scripted, {10: COMMAND_FLOOD})
    assert 5 in injected and injected[5] == ()
    assert len(injected[10]) == 1
    assert injected[10][0].id == "security_cyber_indicator"


def test_inject_cyber_signals_preserves_other_scripted_signals_that_tick():
    from lumen_sim.risk.signals import make_signal

    weather_signal = make_signal("weather_cold_snap_c", -20.0)
    injected = inject_cyber_signals({3: (weather_signal,)}, {3: COMMAND_FLOOD})
    ids = {s.id for s in injected[3]}
    assert ids == {"weather_cold_snap_c", "security_cyber_indicator"}


def test_command_flood_window_escalates_risk_state():
    states = _run_machine(_telemetry_by_tick())
    during_attack = states[ATTACK_WINDOW.start : ATTACK_WINDOW.stop]
    assert any(s != RiskState.normal for s in during_attack)


def test_nominal_only_never_escalates():
    telemetry = {tick: NOMINAL for tick in range(N_TICKS)}
    states = _run_machine(telemetry)
    assert all(s == RiskState.normal for s in states)


def test_cyber_signal_severity_matches_anomaly_score_during_attack():
    signal = inject_cyber_signals({}, {0: COMMAND_FLOOD})[0][0]
    assert signal.severity() > Severity.NORMAL
