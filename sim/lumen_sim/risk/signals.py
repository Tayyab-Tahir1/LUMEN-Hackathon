"""Precursor signal families (docs/PLAN.md §6.3): grid, weather, security, supply, asset, space
weather. Each signal carries a raw `value`, a 4-step severity ladder of thresholds, a lead time and
its source, and reports its own `severity()` so the state machine (`state_machine.py`) never has to
know the unit or direction of any particular signal.

Thresholds below are illustrative demo values, not calibrated to real operational limits -- the
same spirit as docs/MODEL.md §9's documented assumptions. They exist so the state machine has
something real to escalate on.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
from typing import Literal

SignalFamily = Literal["grid", "weather", "security", "supply", "asset", "space_weather"]
SignalDirection = Literal["above", "below"]  # which side of the thresholds is worse


class Severity(IntEnum):
    NORMAL = 0
    WATCH = 1
    WARNING = 2
    READINESS = 3
    EMERGENCY = 4


@dataclass(frozen=True)
class PrecursorSignal:
    """One signal's value at one tick, self-contained enough to grade its own severity."""

    id: str
    family: SignalFamily
    label: str
    value: float
    unit: str
    direction: SignalDirection
    thresholds: tuple[float, float, float, float]  # watch, warning, readiness, emergency
    lead_time_h: float
    source: str

    def severity(self) -> Severity:
        watch, warning, readiness, emergency = self.thresholds
        ladder = (
            (Severity.EMERGENCY, emergency),
            (Severity.READINESS, readiness),
            (Severity.WARNING, warning),
            (Severity.WATCH, watch),
        )
        for level, threshold in ladder:
            crossed = self.value >= threshold if self.direction == "above" else self.value <= threshold
            if crossed:
                return level
        return Severity.NORMAL


# id -> family/label/unit/direction/thresholds/source/default lead time. Thresholds are
# (watch, warning, readiness, emergency); for direction="below" they still read low-to-high but the
# comparison in `severity()` flips to <=.
SIGNAL_SPECS: dict[str, dict] = {
    # Grid (Elering dashboard API)
    "grid_frequency_hz": {
        "family": "grid", "label": "Grid frequency deviation", "unit": "Hz", "direction": "above",
        # Nordic/Baltic normal band is +/-0.1 Hz; ENTSO-E alert states widen from there.
        "thresholds": (0.1, 0.2, 0.35, 0.5),
        "source": "elering", "lead_time_h": 0.25,
    },
    "grid_balance_mw": {
        "family": "grid", "label": "System balance deficit", "unit": "MW", "direction": "above",
        "thresholds": (50.0, 100.0, 200.0, 400.0),  # illustrative Baltic-scale imbalance bands
        "source": "elering", "lead_time_h": 0.25,
    },
    "reserve_margin_pct": {
        "family": "grid", "label": "Operating reserve margin", "unit": "%", "direction": "below",
        # lower reserve is worse; N-1 comfort band assumed at ~15%
        "thresholds": (15.0, 10.0, 5.0, 2.0),
        "source": "elering", "lead_time_h": 1.0,
    },
    "import_capacity_loss_pct": {
        "family": "grid", "label": "Import capacity lost vs baseline", "unit": "%", "direction": "above",
        # Estlink 2 (25 Dec 2024): 1016 -> 358 MW is a ~65% loss -> lands at Readiness, not
        # Emergency: a capacity-cap event alone (no cell outages) is a lower-severity precursor
        # than an actual physical blackout, by design (docs/briefs/S4-fixes.md).
        "thresholds": (10.0, 30.0, 50.0, 80.0),
        "source": "elering", "lead_time_h": 2.0,
    },
    # Weather (Open-Meteo)
    "weather_cold_snap_c": {
        "family": "weather", "label": "Forecast cold snap", "unit": "°C", "direction": "below",
        # Tallinn design cold is around -20 to -25C; -25C is the coldsnap preset's peak
        "thresholds": (-10.0, -15.0, -20.0, -25.0),
        "source": "open-meteo", "lead_time_h": 48.0,
    },
    "weather_storm_ice_index": {
        "family": "weather", "label": "Storm / ice load index", "unit": "index 0-10", "direction": "above",
        "thresholds": (3.0, 5.0, 7.0, 9.0),  # composite wind+ice index, illustrative
        "source": "open-meteo", "lead_time_h": 24.0,
    },
    "weather_heatwave_c": {
        "family": "weather", "label": "Forecast heatwave", "unit": "°C", "direction": "above",
        "thresholds": (28.0, 32.0, 35.0, 38.0),
        "source": "open-meteo", "lead_time_h": 48.0,
    },
    "weather_low_wind_solar_pct": {
        "family": "weather", "label": "Combined wind+solar output", "unit": "% of rated",
        "direction": "below",  # a low-output spell (a "dunkelflaute") is the bad direction
        "thresholds": (20.0, 12.0, 7.0, 3.0),
        "source": "open-meteo", "lead_time_h": 24.0,
    },
    # Security
    "security_cyber_indicator": {
        "family": "security", "label": "Cyber intrusion anomaly score", "unit": "score 0-1",
        "direction": "above",
        "thresholds": (0.3, 0.5, 0.7, 0.9),  # simulated IT anomaly feed, 0-1 scale
        "source": "simulated-ids", "lead_time_h": 4.0,
    },
    "security_air_raid_drone": {
        "family": "security", "label": "Air-raid / drone alert level", "unit": "level 0-1",
        "direction": "above",
        "thresholds": (0.25, 0.5, 0.75, 1.0),
        "source": "civil-defence-feed", "lead_time_h": 0.5,
    },
    # Supply
    "supply_fuel_gas_days": {
        "family": "supply", "label": "Fuel/gas stock remaining", "unit": "days", "direction": "below",
        "thresholds": (14.0, 7.0, 3.0, 1.0),
        "source": "supply-register", "lead_time_h": 72.0,
    },
    # Asset
    "asset_aging_cable_failure_prob": {
        "family": "asset", "label": "Ageing-cable failure probability", "unit": "probability 0-1",
        "direction": "above",
        "thresholds": (0.1, 0.25, 0.45, 0.7),  # age-based hazard curve, illustrative
        "source": "asset-register", "lead_time_h": 0.0,  # a failure is discovered, not forecast
    },
    # Space weather
    "space_weather_kp": {
        "family": "space_weather", "label": "Geomagnetic Kp index", "unit": "Kp 0-9", "direction": "above",
        "thresholds": (5.0, 6.0, 7.0, 8.0),  # NOAA G1-G4 storm scale roughly maps to Kp 5-8+
        "source": "noaa", "lead_time_h": 24.0,
    },
}


def make_signal(
    signal_id: str, value: float, *, lead_time_h: float | None = None, source: str | None = None,
) -> PrecursorSignal:
    """Builds a `PrecursorSignal` from the registry; raises `KeyError` for an unknown id."""
    spec = SIGNAL_SPECS[signal_id]
    return PrecursorSignal(
        id=signal_id,
        family=spec["family"],
        label=spec["label"],
        value=value,
        unit=spec["unit"],
        direction=spec["direction"],
        thresholds=spec["thresholds"],
        lead_time_h=spec["lead_time_h"] if lead_time_h is None else lead_time_h,
        source=spec["source"] if source is None else source,
    )


def cyber_signal_from_telemetry(
    features: dict[str, float], *, lead_time_h: float | None = None
) -> PrecursorSignal:
    """Builds `security_cyber_indicator` from a real (or `ml_generate_telemetry.py`-synthetic)
    telemetry feature dict via the S7 anomaly detector (`ml.anomaly.score`, docs/ML.md) -- an
    additive alternative for callers that have a feature vector, not a replacement for
    `scenarios/risk_timeline.py`'s scripted demo ramp, which still drives the coldsnap/strike
    presets unchanged. `ml.anomaly.score` itself falls back to a heuristic when
    `sim/models/cyber_iforest.pkl` is absent, so this never raises for a missing artifact."""
    from lumen_sim.ml.anomaly import score

    return make_signal("security_cyber_indicator", score(features), lead_time_h=lead_time_h)


def inject_live_grid_signals(
    risk_signals_by_tick: dict[int, tuple[PrecursorSignal, ...]],
    *,
    frequency_hz: float,
    balance_mw: float,
    n_ticks: int,
) -> dict[int, tuple[PrecursorSignal, ...]]:
    """S8 "live toggle" (docs/API.md): overrides `grid_frequency_hz`/`grid_balance_mw` for every
    tick `0..n_ticks-1` with a **single** live Elering reading, held constant for the whole run --
    a single live reading, not a time series (same honesty `inject_cyber_signals`'s ramp
    documents). `import_capacity_loss_pct` is deliberately left untouched: Elering's
    `system/with-plan` API has no cross-border import-capacity field to source it from honestly, so
    it stays on the scripted per-scenario ramp regardless of live mode."""
    frequency_signal = make_signal("grid_frequency_hz", abs(frequency_hz - 50.0), source="elering-live")
    balance_signal = make_signal("grid_balance_mw", abs(balance_mw), source="elering-live")
    live_ids = {frequency_signal.id, balance_signal.id}
    updated = dict(risk_signals_by_tick)
    for tick in range(n_ticks):
        other_signals = tuple(s for s in updated.get(tick, ()) if s.id not in live_ids)
        updated[tick] = (*other_signals, frequency_signal, balance_signal)
    return updated


def inject_cyber_signals(
    risk_signals_by_tick: dict[int, tuple[PrecursorSignal, ...]],
    telemetry_by_tick: dict[int, dict[str, float]],
    *, lead_time_h: float | None = None,
) -> dict[int, tuple[PrecursorSignal, ...]]:
    """**Wires the cyber anomaly detector into a real tick loop** (S7 fix round 1, item 9) without
    editing `engine/stepper.py` (out of this worker's write scope, docs/briefs/S7-lumen-ml.md):
    `Stepper.risk_signals_by_tick` is a plain `dict[int, tuple[PrecursorSignal, ...]]` field the
    scenario-building code assigns before `Stepper.run()` -- `Stepper._risk_scores` just reads
    `self.risk_signals_by_tick.get(tick, ())` every tick unchanged. This function takes that same
    dict plus a `{tick: telemetry_features}` feed, and returns a **new** dict with each tick's
    `security_cyber_indicator` entry replaced (or added) by `cyber_signal_from_telemetry`'s live
    score -- every other signal in the timeline (weather, grid, ...) passes through untouched. A
    caller wires a real run with:
        `stepper.risk_signals_by_tick = inject_cyber_signals(stepper.risk_signals_by_tick, telemetry_by_tick)`
    before `stepper.run(...)`. `sim/tests/test_ml_cyber_wiring.py` exercises the full path: an
    injected-attack telemetry window raises `security_cyber_indicator`'s severity through
    `RiskStateMachine.step`, not just `anomaly.score` in isolation.
    """
    updated = dict(risk_signals_by_tick)
    for tick, features in telemetry_by_tick.items():
        cyber_signal = cyber_signal_from_telemetry(features, lead_time_h=lead_time_h)
        other_signals = tuple(s for s in updated.get(tick, ()) if s.id != cyber_signal.id)
        updated[tick] = (*other_signals, cyber_signal)
    return updated
