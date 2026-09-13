"""Scenario/controller registry shared by the run lifecycle and the /scenarios listing.

Combines the S2/S3 presets (`scenarios.base`) with the S4 historical case library
(`scenarios.library`) into one id -> builder map, and the three current-practice baselines with
the Lumen MILP controller into one id -> factory map, mirroring `scenarios.run_compare`'s wiring
exactly (docs/briefs/S4-lumen-api.md addendum: "`run_compare` is the reference").
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from lumen_sim.data.loaders import load_city
from lumen_sim.domain import City
from lumen_sim.engine.baselines import Controller
from lumen_sim.optim.controller import MilpController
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
from lumen_sim.scenarios.library import PRESETS as LIBRARY_PRESETS

LUMEN_CONTROLLER_NAME = "lumen_milp"
CONTROLLER_NAMES = (
    "tallinn_line_rotation", "valencia_gensets_only", "lviv_groups_diesel", LUMEN_CONTROLLER_NAME,
)

_BASE_SCENARIOS = {"tallinn_coldsnap": tallinn_coldsnap, "lviv_strike": lviv_strike}


def scenario_ids() -> list[str]:
    return sorted({*_BASE_SCENARIOS, *LIBRARY_PRESETS})


def build_scenario(scenario_id: str, city: City) -> Scenario:
    if scenario_id in _BASE_SCENARIOS:
        return _BASE_SCENARIOS[scenario_id](city)
    if scenario_id in LIBRARY_PRESETS:
        return LIBRARY_PRESETS[scenario_id].build(city)
    raise KeyError(f"unknown scenario id {scenario_id!r}; see scenario_ids()")


def scenario_description(scenario_id: str) -> dict:
    if scenario_id in _BASE_SCENARIOS:
        return {
            "id": scenario_id, "event_name": scenario_id, "source": "S2/S3 preset",
            "narrative": None, "current_practice_baseline": None,
        }
    preset = LIBRARY_PRESETS[scenario_id]
    return {
        "id": preset.id, "event_name": preset.event_name, "event_date": preset.event_date,
        "narrative": preset.narrative, "as_happened_summary": preset.as_happened_summary,
        "current_practice_baseline": preset.current_practice_baseline,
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


def build_context(scenario_id: str) -> ScenarioContext:
    city = augment_with_synthetic_assets(load_city("tallinn"))
    scenario = build_scenario(scenario_id, city)
    coldest_temp_c = min(scenario.weather_series_c)
    fleet = build_der_fleet(city, coldest_temp_c)
    # A scenario that fixes its own import cap (e.g. library's estlink_import_cap) wins; otherwise
    # fall back to run_compare's deficit assumption for cell-level hazard presets.
    cap = scenario.grid_import_cap_kw
    if cap is None:
        cap = TALLINN_AVAILABLE_IMPORT_FRACTION * citywide_demand_kw(city, coldest_temp_c)
    return ScenarioContext(
        scenario_id=scenario_id, city=city, scenario=scenario, fleet=fleet, grid_import_cap_kw=cap
    )


def build_controller(name: str, ctx: ScenarioContext) -> Controller:
    if name == LUMEN_CONTROLLER_NAME:
        coarse = 24 if ctx.scenario.horizon_h > 48 else 8
        return build_milp_controller(ctx.city, ctx.fleet, start=ctx.scenario.start, coarse_tick_span=coarse)
    baselines = build_baselines(ctx.city, ctx.fleet)
    if name not in baselines:
        raise KeyError(f"unknown controller {name!r}; see CONTROLLER_NAMES")
    return baselines[name]


def is_milp(controller: Controller) -> bool:
    return isinstance(controller, MilpController)


def default_start(ctx: ScenarioContext) -> datetime:
    return ctx.scenario.start
