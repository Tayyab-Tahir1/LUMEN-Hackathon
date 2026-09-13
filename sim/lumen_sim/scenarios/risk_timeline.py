"""Per-scenario precursor signal declarations (S4-fixes H2): ties `risk.state_machine.ramp_precursor`
to each preset's own hazard timeline so the risk state machine escalates before the outage hits,
instead of every `TickRecord.risk` staying empty in real runs.

Signal choices per scenario, matching the S4-fixes brief's mapping:
- `tallinn_coldsnap` / `chp_loss` (reuses coldsnap timing): forecast cold snap + tightening reserve margin.
- `lviv_strike`: air-raid/drone alert.
- `cyber_scada`: cyber intrusion indicator (drives `degraded_mode`, see `api.runs`).
- `estlink_import_cap`: import-capacity loss.
- `storm_multiday`: storm/ice forecast.
- `aging_cable`: ageing-cable failure probability.
- `valencia_blackout`: grid frequency deviation (Iberian 2025's cascading-trip signature).
"""

from __future__ import annotations

from dataclasses import dataclass

from lumen_sim.engine.clock import TICKS_PER_HOUR
from lumen_sim.risk.signals import PrecursorSignal
from lumen_sim.risk.state_machine import ramp_precursor
from lumen_sim.scenarios.base import Scenario


@dataclass(frozen=True)
class PrecursorSpec:
    signal_id: str
    lead_time_h: float
    baseline_value: float
    peak_value: float


# Each scenario/preset id -> the precursor signals its replay declares. Every spec's lead time is
# clamped to the scenario's own hazard trigger tick (a hazard that fires at t=0, e.g. `lviv_strike`,
# has no room for lead time within the replay -- the signal is already at peak from tick 0, which is
# the honest representation of a no-notice event).
PRECURSOR_SPECS: dict[str, tuple[PrecursorSpec, ...]] = {
    "tallinn_coldsnap": (
        PrecursorSpec("weather_cold_snap_c", lead_time_h=24.0, baseline_value=5.0, peak_value=-25.0),
        PrecursorSpec("reserve_margin_pct", lead_time_h=24.0, baseline_value=25.0, peak_value=3.0),
    ),
    "chp_loss": (
        PrecursorSpec("weather_cold_snap_c", lead_time_h=24.0, baseline_value=5.0, peak_value=-25.0),
        PrecursorSpec("supply_fuel_gas_days", lead_time_h=48.0, baseline_value=30.0, peak_value=1.0),
    ),
    "lviv_strike": (
        # peak_value=1.0 (not 0.9) so a live strike actually crosses the Emergency threshold
        # (docs/risk/signals.py's `security_air_raid_drone` thresholds top out at 1.0) -- 0.9 only
        # reached Readiness, understating a real, ongoing missile/drone attack.
        PrecursorSpec("security_air_raid_drone", lead_time_h=1.0, baseline_value=0.05, peak_value=1.0),
    ),
    "cyber_scada": (
        PrecursorSpec("security_cyber_indicator", lead_time_h=2.0, baseline_value=0.05, peak_value=0.95),
    ),
    "estlink_import_cap": (
        PrecursorSpec("import_capacity_loss_pct", lead_time_h=2.0, baseline_value=5.0, peak_value=65.0),
    ),
    "storm_multiday": (
        PrecursorSpec("weather_storm_ice_index", lead_time_h=24.0, baseline_value=1.0, peak_value=9.0),
    ),
    "aging_cable": (
        PrecursorSpec(
            "asset_aging_cable_failure_prob", lead_time_h=0.0, baseline_value=0.05, peak_value=0.7
        ),
    ),
    "valencia_blackout": (
        PrecursorSpec("grid_frequency_hz", lead_time_h=0.25, baseline_value=0.02, peak_value=0.5),
    ),
}


def _hazard_trigger_tick(scenario: Scenario) -> int:
    return scenario.hazard_events[0].trigger_tick if scenario.hazard_events else 0


def risk_signals_by_tick(
    scenario_id: str, scenario: Scenario, n_ticks: int
) -> dict[int, tuple[PrecursorSignal, ...]]:
    """Every tick's precursor signals for `scenario_id`, or `{}` for a preset with none declared
    (behaves exactly as before S4 -- an empty `Stepper.risk_signals_by_tick`)."""
    specs = PRECURSOR_SPECS.get(scenario_id, ())
    if not specs:
        return {}
    trigger_tick = _hazard_trigger_tick(scenario)
    return {
        tick: tuple(
            ramp_precursor(
                spec.signal_id, tick, trigger_tick=trigger_tick,
                lead_time_ticks=min(round(spec.lead_time_h * TICKS_PER_HOUR), trigger_tick),
                baseline_value=spec.baseline_value, peak_value=spec.peak_value,
            )
            for spec in specs
        )
        for tick in range(n_ticks)
    }
