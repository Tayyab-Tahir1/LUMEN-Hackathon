"""Replay computation (S8 "Replays", docs/API.md): for one case-library preset, runs its documented
`current_practice_baseline` controller AND `lumen_milp` over the same full-horizon city/fleet/hazard
timeline (mirrors `scenarios.run_compare` via `api.registry`, plus `api.runs.wrap_for_risk` for
`cyber_scada`'s degraded-mode substitution), computes KPIs for both via `kpi.compute_kpis`, and
packages a compact per-tick series plus deltas -- the payload `GET /replays/{id}` serves, on-disk
cached by `api.replays`.

Lives in `api/`, not `engine/`, because it depends on `api.registry`/`api.runs` (the engine layer
must not import the API layer back -- see `engine.records`'s module docstring); framework-free
(no FastAPI import) so it is unit-testable without an HTTP client, matching `api.runs`'s own
convention. Split into `run_replay_controller`/`assemble_replay` (rather than one `compute_replay`
function) so `api.replays.ReplayManager` can report a coarse two-phase `progress` between the two
controller runs instead of only "running" with no detail.
"""

from __future__ import annotations

from typing import Any

from lumen_sim.api.registry import build_context, build_controller
from lumen_sim.api.runs import build_stepper, wrap_for_risk
from lumen_sim.domain import SHELTER_KINDS
from lumen_sim.engine.records import TickRecord
from lumen_sim.kpi import compute_kpis
from lumen_sim.kpi.metrics import (
    COMFORT_VOLL_FRACTION,
    COMFORT_VOLL_SENSITIVITY_FRACTIONS,
    CRISIS_TARIFF_EUR_PER_KWH,
    DIESEL_EMISSION_KG_PER_KWH,
    DIESEL_PRICE_EUR_PER_KWH,
    GRID_CARBON_INTENSITY_KG_PER_KWH,
    VOLL_EUR_PER_KWH_BY_TIER,
)
from lumen_sim.scenarios.library import PRESETS, LibraryPreset

LUMEN_CONTROLLER_NAME = "lumen_milp"

# S8 bug report (Lumen supervisor fable): every euro/CO2 figure in `deltas` is built from
# illustrative demo constants, not measured prices/intensities -- `assemble_replay` exposes them
# verbatim in the payload's `assumptions` so a reader of a pitch number can see exactly what it is
# (and is not) computed from, rather than only finding them by reading `kpi/metrics.py`.
ASSUMPTIONS: dict[str, Any] = {
    "voll_eur_per_kwh_by_tier": {tier.value: v for tier, v in VOLL_EUR_PER_KWH_BY_TIER.items()},
    "diesel_price_eur_per_kwh": DIESEL_PRICE_EUR_PER_KWH,
    "crisis_tariff_eur_per_kwh": CRISIS_TARIFF_EUR_PER_KWH,
    "diesel_emission_kg_per_kwh": DIESEL_EMISSION_KG_PER_KWH,
    "grid_carbon_intensity_kg_per_kwh": GRID_CARBON_INTENSITY_KG_PER_KWH,
    "comfort_voll_fraction": COMFORT_VOLL_FRACTION,
    "comfort_voll_sensitivity_fractions": list(COMFORT_VOLL_SENSITIVITY_FRACTIONS),
    "note": (
        "Every figure above is an illustrative demo assumption (lumen_sim/kpi/metrics.py module "
        "docstring), not a measured price or emissions factor -- VoLL in particular encodes "
        "dispatch priority (T0-D/T0 25-250x T4), not a real market value of lost load. "
        "comfort_voll_fraction is a SEPARATE, independently-chosen assumption (not the MILP's own "
        "internal comfort_epsilon objective weight, which would be circular to reuse for pricing "
        "the MILP's own output) -- see kpi.metrics.unserved_comfort_value_eur."
    ),
}


def _tick_series_entry(tick: TickRecord) -> dict[str, Any]:
    """City-total, compact per-tick row (docs/API.md "Replays" `series`) -- essential/comfort
    served+shed summed across every cell/tier, this tick's `grid_import_kw`, and `risk.state`'s
    ordinal. Not the full `TickRecord`: a replay does not expose per-cell/per-asset detail."""
    return {
        "tick": tick.tick,
        "timestamp": tick.timestamp.isoformat(),
        "essential_served_kw": sum(c.essential_served_kw for c in tick.cells),
        "essential_shed_kw": sum(c.essential_shed_kw for c in tick.cells),
        "comfort_served_kw": sum(c.comfort_served_kw for c in tick.cells),
        "comfort_shed_kw": sum(c.comfort_shed_kw for c in tick.cells),
        "grid_import_kw": tick.grid_import_kw,
        "risk_state": int(tick.risk.get("state", 0)),
    }


def run_replay_controller(preset: LibraryPreset, controller_name: str) -> dict[str, Any]:
    """Runs one controller over `preset`'s full horizon and returns `{controller_name, kpis,
    series}` -- half of a replay (`assemble_replay` combines the as-happened and with-Lumen
    halves). May take minutes for a long-horizon preset with `lumen_milp`'s solve
    (`storm_multiday` is 336 ticks) -- callers that must stay responsive run this off the request
    thread, see `api/replays.py`."""
    ctx = build_context(preset.id)
    n_ticks = len(ctx.scenario.weather_series_c)
    controller = build_controller(controller_name, ctx)
    controller = wrap_for_risk(controller, ctx, n_ticks)
    stepper = build_stepper(ctx, n_ticks)
    ticks: list[TickRecord] = []
    result = stepper.run(controller, n_ticks, on_tick=ticks.append)
    # domain.SHELTER_KINDS (school/community_centre/sports_hall), not a literal `kind == "shelter"`
    # -- no real OSM pipeline ever tags a site that way (S8, Opus review HIGH #5).
    shelter_sites = [s for s in ctx.city.sites if s.kind in SHELTER_KINDS]
    kpis = compute_kpis(
        city=ctx.city, result=result, ticks=ticks, ev_clusters=ctx.fleet.ev_clusters,
        gensets=ctx.fleet.gensets, batteries=ctx.fleet.batteries, shelter_sites=shelter_sites,
        weather_series_c=ctx.scenario.weather_series_c, start=ctx.scenario.start,
    )
    return {
        "controller_name": controller_name, "kpis": kpis,
        "series": [_tick_series_entry(t) for t in ticks],
    }


def _unserved_essential_kwh(kpis: dict) -> float:
    return sum(kpis["essential_shed_kwh_by_tier"].values())


def _unserved_comfort_kwh(kpis: dict) -> float:
    return sum(kpis["comfort_shed_kwh_by_tier"].values())


def _unserved_kwh(kpis: dict) -> float:
    return _unserved_essential_kwh(kpis) + _unserved_comfort_kwh(kpis)


# S8 bug fix (Opus review HIGH #4/decision, Lumen supervisor fable): dispatch is byte-identical
# between the two arms whenever `CyberDegradedController` has substituted the same rule-based
# baseline for whichever controller a run requested (see `api.runs.wrap_for_risk`) -- comparing
# every core dispatch field catches this generically rather than hardcoding `cyber_scada`'s preset
# id, so any future preset with the same substitution behaviour is detected the same way.
_DISPATCH_COMPARISON_KPI_KEYS = (
    "essential_served_kwh_by_tier", "essential_shed_kwh_by_tier",
    "comfort_served_kwh_by_tier", "comfort_shed_kwh_by_tier",
)


def _dispatch_differs(ah_kpis: dict, wl_kpis: dict) -> bool:
    return any(ah_kpis[key] != wl_kpis[key] for key in _DISPATCH_COMPARISON_KPI_KEYS)


_CYBER_SCADA_DISPATCH_NOTE = (
    "When SCADA is lost both arms run the same rule-based stack; Lumen's value here is detection "
    "and the degraded-mode procedure, not dispatch."
)
_DISPATCH_NOTES_BY_PRESET_ID: dict[str, str] = {"cyber_scada": _CYBER_SCADA_DISPATCH_NOTE}

_CO2_CAVEAT = (
    "Lumen's gross diesel CO2 is higher than current practice's for this event. This can be a "
    "legitimate result, not a regression: Lumen dispatches gensets to keep materially more "
    "essential load served (see as_happened/with_lumen kpis.essential_served_kwh_by_tier) rather "
    "than shedding it, so a higher absolute diesel burn can accompany far less unserved load. "
    "Compare kpis.co2_intensity_kg_per_mwh_served between the two arms for a load-adjusted view "
    "before reading the absolute co2_kg delta alone."
)
_FUEL_COST_CAVEAT = (
    "Lumen's fuel cost is higher than current practice's for this event. This can be a legitimate "
    "result: Lumen dispatches gensets to keep more essential load served rather than shedding it, "
    "so higher fuel spend can accompany far less unserved essential load -- compare "
    "deltas.unserved_essential_value_eur (25-200x the fuel price per kWh by construction) alongside "
    "this figure rather than reading fuel cost alone."
)
_ESSENTIAL_VALUE_CAVEAT = (
    "Lumen leaves MORE essential-tier value unserved than current practice for this event. Check "
    "deltas.survival_hours_by_tier and deltas.unserved_comfort_value_eur alongside this figure: a "
    "real MILP trade-off (a little comfort-tier shedding to protect a scarcer resource elsewhere) "
    "reads differently from a genuine regression -- this figure alone does not distinguish them."
)


def _deltas(as_happened: dict[str, Any], with_lumen: dict[str, Any]) -> dict[str, Any]:
    """docs/API.md "Replays" `deltas`. Two sign conventions, one per field, documented once here:

    `with_lumen - as_happened` (positive = Lumen is better) for `survival_hours_by_tier` and
    `people_hours_sheltered` -- both already "improvement is positive" KPIs on their own.

    `as_happened - with_lumen` (positive = Lumen saves/avoids N) for every unserved-kwh/value,
    `fuel_cost_eur` and `co2_kg` field -- each is a cost/harm figure where *less* is better, so
    flipping the subtraction keeps "positive = good for Lumen" uniform across every field here.

    `ev_compensation_eur` is the one exception: **not** a delta. It is `with_lumen`'s own
    `ev_owner_earnings_eur` reported as-is, because every current-practice baseline in this case
    library dispatches no V2G by design -- there is no meaningful "current practice also paid EV
    owners X" figure to subtract.

    S8 bug fix (Opus review HIGH #4, Lumen supervisor fable decision): unserved value used to be
    one combined `unserved_value_eur` figure pricing essential and comfort shedding at the same
    full VoLL -- which made a deliberate, minor comfort-for-essential MILP trade-off
    (`valencia_blackout`) read as a net loss. Split into `unserved_essential_value_eur` (full VoLL,
    the headline figure) and `unserved_comfort_value_eur` (VoLL x `COMFORT_VOLL_FRACTION`, plus a
    `_sensitivity` triple at 0.05/0.10/0.25) -- see `kpi.metrics.unserved_comfort_value_eur` and
    `assumptions.comfort_voll_fraction`. `avoided_unserved_value_eur` is kept as their sum (at the
    default fraction) for one headline euro figure.
    """
    ah_kpis, wl_kpis = as_happened["kpis"], with_lumen["kpis"]
    survival = {
        tier: wl_kpis["survival_hours_by_tier"][tier] - hours
        for tier, hours in ah_kpis["survival_hours_by_tier"].items()
    }
    essential_value_delta = (
        ah_kpis["unserved_essential_value_eur"] - wl_kpis["unserved_essential_value_eur"]
    )
    comfort_value_delta = ah_kpis["unserved_comfort_value_eur"] - wl_kpis["unserved_comfort_value_eur"]
    comfort_value_delta_sensitivity = {
        fraction: ah_kpis["unserved_comfort_value_eur_sensitivity"][fraction]
        - wl_kpis["unserved_comfort_value_eur_sensitivity"][fraction]
        for fraction in ah_kpis["unserved_comfort_value_eur_sensitivity"]
    }
    return {
        "survival_hours_by_tier": survival,
        "unserved_kwh": _unserved_kwh(ah_kpis) - _unserved_kwh(wl_kpis),
        "unserved_essential_kwh": _unserved_essential_kwh(ah_kpis) - _unserved_essential_kwh(wl_kpis),
        "unserved_comfort_kwh": _unserved_comfort_kwh(ah_kpis) - _unserved_comfort_kwh(wl_kpis),
        "people_hours_sheltered": wl_kpis["people_hours_sheltered"] - ah_kpis["people_hours_sheltered"],
        "avoided_unserved_value_eur": essential_value_delta + comfort_value_delta,
        "unserved_essential_value_eur": essential_value_delta,
        "unserved_comfort_value_eur": comfort_value_delta,
        "unserved_comfort_value_eur_sensitivity": comfort_value_delta_sensitivity,
        "fuel_cost_eur": ah_kpis["fuel_cost_eur"] - wl_kpis["fuel_cost_eur"],
        "ev_compensation_eur": wl_kpis["ev_owner_earnings_eur"],
        "co2_kg": ah_kpis["diesel_co2_kg"] - wl_kpis["diesel_co2_kg"],
        "dispatch_differs": _dispatch_differs(ah_kpis, wl_kpis),
    }


def assemble_replay(
    preset: LibraryPreset, as_happened: dict[str, Any], with_lumen: dict[str, Any]
) -> dict[str, Any]:
    deltas = _deltas(as_happened, with_lumen)
    dispatch_note = (
        _DISPATCH_NOTES_BY_PRESET_ID.get(preset.id) if not deltas["dispatch_differs"] else None
    )
    narrative = {
        "event_name": preset.event_name, "event_date": preset.event_date,
        "narrative": preset.narrative, "as_happened_summary": preset.as_happened_summary,
        "current_practice_baseline": preset.current_practice_baseline,
        "demo": preset.demo, "limitation": preset.limitation, "proxy": preset.proxy,
        "dispatch_note": dispatch_note,
        "co2_caveat": _CO2_CAVEAT if deltas["co2_kg"] < 0 else None,
        "fuel_cost_caveat": _FUEL_COST_CAVEAT if deltas["fuel_cost_eur"] < 0 else None,
        "unserved_essential_value_caveat": (
            _ESSENTIAL_VALUE_CAVEAT if deltas["unserved_essential_value_eur"] < 0 else None
        ),
    }
    return {
        "preset_id": preset.id, "narrative": narrative,
        "as_happened": as_happened, "with_lumen": with_lumen,
        "deltas": deltas, "assumptions": ASSUMPTIONS,
    }


def compute_replay(preset_id: str) -> dict[str, Any]:
    """Convenience one-shot (used by `scripts/generate_replays.py` and tests that don't need
    progress reporting): runs both controllers and assembles the full payload. Raises `KeyError`
    for an unknown preset id."""
    preset = PRESETS[preset_id]
    as_happened = run_replay_controller(preset, preset.current_practice_baseline)
    with_lumen = run_replay_controller(preset, LUMEN_CONTROLLER_NAME)
    return assemble_replay(preset, as_happened, with_lumen)
