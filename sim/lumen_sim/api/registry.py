"""Scenario/controller registry shared by the run lifecycle and the /scenarios listing.

Combines the S2/S3 presets (`scenarios.base`) with the S4 historical case library
(`scenarios.library`) into one id -> builder map, and the three current-practice baselines with
the Lumen MILP controller into one id -> factory map, mirroring `scenarios.run_compare`'s wiring
exactly (docs/briefs/S4-lumen-api.md addendum: "`run_compare` is the reference").
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime

from lumen_sim.data.loaders import load_city
from lumen_sim.domain import City
from lumen_sim.engine.baselines import Controller
from lumen_sim.imports.apply import apply_der_overlay, load_city_with_overlay
from lumen_sim.optim.controller import MilpController
from lumen_sim.scenarios import applicability
from lumen_sim.scenarios.applicability import ApplicabilityError
from lumen_sim.scenarios.assets import (
    TALLINN_AVAILABLE_IMPORT_FRACTION,
    DerFleet,
    augment_with_synthetic_assets,
    build_baselines,
    build_der_fleet,
    build_milp_controller,
    citywide_demand_kw,
)
from lumen_sim.scenarios.base import Scenario, lviv_strike, tallinn_coldsnap
from lumen_sim.scenarios.library import PRESETS as _LIBRARY_PRESETS
from lumen_sim.scenarios.library_climate import PRESETS as _LIBRARY_CLIMATE_PRESETS

LUMEN_CONTROLLER_NAME = "lumen_milp"
CONTROLLER_NAMES = (
    "tallinn_line_rotation", "valencia_gensets_only", "lviv_groups_diesel", LUMEN_CONTROLLER_NAME,
)

_BASE_SCENARIOS = {"tallinn_coldsnap": tallinn_coldsnap, "lviv_strike": lviv_strike}

# S8 pilot round 3 (docs/briefs/S8-pilot-scenarios.md item 5): the two new library modules combined
# into the one id -> preset map every lookup below already expected -- `library_climate`'s ids
# (heatwave, dana_flood, interconnector_loss) don't collide with `library`'s, so a plain merge is
# enough; a real collision would be a bug worth failing loudly on rather than silently overriding.
if _LIBRARY_PRESETS.keys() & _LIBRARY_CLIMATE_PRESETS.keys():
    raise RuntimeError("scenarios.library and scenarios.library_climate define overlapping preset ids")
LIBRARY_PRESETS = {**_LIBRARY_PRESETS, **_LIBRARY_CLIMATE_PRESETS}

# City-neutral display names (S8 pilot fix round 1 Phase B closer #3): every scenario's `id` and
# `event_name` name a specific real place (`event_name` documents which historical event actually
# calibrated the preset's numbers, e.g. "Tallinn cold snap", and stays as-is) -- but `build_scenario`
# runs the exact same preset unchanged on Helsinki or Valencia (docs/citypack), so a Helsinki mentor
# picking a scenario off a list should not see "Tallinn cold snap" for a run that is about to
# execute entirely on their own city's pack. `title` is what a scenario picker should show instead:
# a physical description of the hazard, with the calibrating event kept as a parenthetical anchor
# where one exists, never the city name on its own.
SCENARIO_TITLES: dict[str, str] = {
    "tallinn_coldsnap": "Cold snap (−25 °C)",
    "lviv_strike": "Substation strikes (2022 wartime doctrine)",
    "valencia_blackout": "Total blackout (Iberian 2025 anchor)",
    "cyber_scada": "Grid SCADA cyberattack (Ukraine doctrine)",
    "estlink_import_cap": "Interconnector import-capacity loss",
    "storm_multiday": "Multi-day storm",
    "aging_cable": "Ageing HV cable failure",
    "chp_loss": "District-heating/CHP loss (cold-snap compound)",
    # S8 pilot round 3 (docs/briefs/S8-pilot-scenarios.md item 5): heatwave/interconnector_loss
    # always get a city-parameterised override from `applicability.parameterise` (design_hot_c /
    # the city's own interconnector names) wherever a climate/energy_system profile exists, so
    # these two are just the fallback for a city with none. dana_flood is Valencia-only by
    # construction (`applicability.PRESET_APPLICABILITY`), but the title stays city-neutral like
    # every other preset (`test_scenario_titles_are_city_neutral`) -- "DANA" alone identifies the
    # real event without spelling out the city.
    "heatwave": "Heatwave",
    "interconnector_loss": "Interconnector loss",
    "dana_flood": "Flash flood (DANA, Oct 2024)",
}


def scenario_ids() -> list[str]:
    return sorted({*_BASE_SCENARIOS, *LIBRARY_PRESETS})


def build_scenario(scenario_id: str, city: City) -> Scenario:
    if scenario_id in _BASE_SCENARIOS:
        return _BASE_SCENARIOS[scenario_id](city)
    if scenario_id in LIBRARY_PRESETS:
        return LIBRARY_PRESETS[scenario_id].build(city)
    raise KeyError(f"unknown scenario id {scenario_id!r}; see scenario_ids()")


def scenario_description(scenario_id: str, city_id: str = "tallinn") -> dict:
    """`city_id` (S8 pilot round 3, docs/briefs/S8-pilot-scenarios.md item 4) drives `applicable`/
    `reason` (`scenarios.applicability.evaluate`) and a city-parameterised `title` where one exists
    (`applicability.parameterise`) -- e.g. Helsinki's own design cold temperature for
    `tallinn_coldsnap`, not Tallinn's. `city_id` defaults to `"tallinn"` so every existing caller
    that does not pass one keeps seeing exactly what it saw before this round."""
    title = SCENARIO_TITLES.get(scenario_id, scenario_id)
    title = applicability.parameterise(scenario_id, city_id).get("title", title) or title
    applicable, reason = applicability.evaluate(scenario_id, city_id)
    if scenario_id in _BASE_SCENARIOS:
        return {
            "id": scenario_id, "event_name": scenario_id, "title": title, "source": "S2/S3 preset",
            "narrative": None, "current_practice_baseline": None,
            "applicable": applicable, "reason": reason,
        }
    preset = LIBRARY_PRESETS[scenario_id]
    return {
        "id": preset.id, "event_name": preset.event_name, "title": title, "event_date": preset.event_date,
        "narrative": preset.narrative, "as_happened_summary": preset.as_happened_summary,
        "current_practice_baseline": preset.current_practice_baseline,
        "applicable": applicable, "reason": reason,
    }


@dataclass(frozen=True)
class ScenarioContext:
    """Everything an engine run needs, built once per scenario id (docs/ENGINE.md wiring, matching
    `scenarios.run_compare.PresetRun`/`make_stepper`)."""

    scenario_id: str
    city: City
    scenario: Scenario
    fleet: DerFleet
    grid_import_cap_kw: float | None


def build_context(
    scenario_id: str, city_id: str = "tallinn", *, baseline: bool = False, force: bool = False
) -> ScenarioContext:
    """`city_id` defaults to `"tallinn"` so every existing caller (tests, cached replays, the web
    app) keeps working unchanged (S8 pilot fix round 1 Phase B item 13).

    `baseline=True` is the `?baseline=true` escape hatch (item 14): skips this city's bring-your-
    data overlay entirely and runs the untouched OSM pack, for a caller that wants to compare
    against or ignore locally-imported data. Default `False` applies the overlay -- the common case
    once a city has uploaded anything.

    S8 pilot round 3 (docs/briefs/S8-pilot-scenarios.md item 4): raises `ApplicabilityError` for a
    (scenario_id, city_id) pair `scenarios.applicability.evaluate` rejects (e.g. `tallinn_coldsnap`
    on Valencia), unless `force=True` -- the caller (`routes_runs.create_run`) turns that into a 422
    with the reason, or lets `force=true` bypass it for an explicit experiment.
    """
    applicable, reason = applicability.evaluate(scenario_id, city_id)
    if not applicable and not force:
        raise ApplicabilityError(scenario_id, city_id, reason or "not applicable")
    city = load_city(city_id) if baseline else load_city_with_overlay(city_id)
    city = augment_with_synthetic_assets(city)
    scenario = build_scenario(scenario_id, city)
    # item 4/6: a cold-snap-shaped preset's hardcoded temperature constant is replaced with this
    # city's OWN design-cold temperature (`applicability.temperature_override_c`) -- e.g. Helsinki's
    # -26 C, not Tallinn's -25 C -- without editing scenarios/base.py or scenarios/library.py.
    override_temp_c = applicability.temperature_override_c(scenario_id, city_id)
    if override_temp_c is not None:
        n_ticks = len(scenario.weather_series_c)
        scenario = replace(scenario, weather_series_c=tuple(override_temp_c for _ in range(n_ticks)))
    coldest_temp_c = min(scenario.weather_series_c)
    fleet = build_der_fleet(city, coldest_temp_c)
    if not baseline:
        fleet = apply_der_overlay(city_id, city, fleet)
    # A scenario that fixes its own import cap (e.g. library's estlink_import_cap) wins; otherwise
    # fall back to run_compare's deficit assumption for cell-level hazard presets.
    cap = scenario.grid_import_cap_kw
    if cap is None:
        cap = TALLINN_AVAILABLE_IMPORT_FRACTION * citywide_demand_kw(city, coldest_temp_c)
    return ScenarioContext(
        scenario_id=scenario_id, city=city, scenario=scenario, fleet=fleet, grid_import_cap_kw=cap
    )


# S9: the presets whose shortfall is a city-wide import cap with every cell still energised -- the
# only place grid-connected DER dispatch changes anything (docs/ENGINE.md "Grid-connected DER").
GRID_CONNECTED_DER_SCENARIO_IDS: frozenset[str] = frozenset({"estlink_import_cap", "interconnector_loss"})


def build_controller(name: str, ctx: ScenarioContext) -> Controller:
    if name == LUMEN_CONTROLLER_NAME:
        coarse = 24 if ctx.scenario.horizon_h > 48 else 8
        return build_milp_controller(
            ctx.city, ctx.fleet, start=ctx.scenario.start, coarse_tick_span=coarse,
            grid_connected_der=ctx.scenario_id in GRID_CONNECTED_DER_SCENARIO_IDS,
        )
    baselines = build_baselines(ctx.city, ctx.fleet)
    if name not in baselines:
        raise KeyError(f"unknown controller {name!r}; see CONTROLLER_NAMES")
    return baselines[name]


def is_milp(controller: Controller) -> bool:
    return isinstance(controller, MilpController)


def default_start(ctx: ScenarioContext) -> datetime:
    return ctx.scenario.start
