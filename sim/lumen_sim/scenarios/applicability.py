"""Per-city scenario applicability (docs/briefs/S8-pilot-scenarios.md item 4).

Before this module every preset was offered for every city -- a Tallinn-style cold snap was
offered for Valencia, which has no cold-climate design condition at all (Tayyab, 20 Sep: "cold
snap is not true for Valencia; the situations should be according to the city."). Each preset here
declares `requires` (a predicate over that city's `data.loaders.city_meta()` dict -- climate/
energy_system nested keys `citypack.build._patch_city_meta` writes onto `city.json`) and an
optional `temperature_design_key` that overrides a built `Scenario`'s temperature with the city's
own design value (via `temperature_override_c`) instead of the constant a builder like
`scenarios.base.tallinn_coldsnap` bakes in, plus an optional `title_for` for a city-parameterised
title (via `parameterise`/`parameterised_title`).

`api.registry.build_context` calls `evaluate` (raising `ApplicabilityError` unless `force=true`)
then `temperature_override_c` right after building the scenario (before fleet sizing reads
`scenario.weather_series_c`, so a parameterised design temp also sizes gensets correctly);
`api.routes_runs.create_run`/`api.compare.CompareManager.create` propagate that same
`ApplicabilityError` as a 422; `GET /scenarios?city_id=` (`api.registry.scenario_description`)
calls both `evaluate` and `parameterise` to annotate each preset per the query's city.

A preset with no entry in `PRESET_APPLICABILITY` is always applicable and never parameterised --
that is the pre-existing behaviour, so an unlisted (e.g. future) preset id fails open rather than
silently disappearing from every city's list.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from lumen_sim.data.loaders import city_meta as _load_city_meta

# Documented judgement-call thresholds, not physical constants -- see docs/DATA.md "Scenario
# applicability thresholds" for the reasoning behind each one.
COLD_CLIMATE_DESIGN_C = -10.0  # Tallinn -25, Helsinki -26 both pass; Valencia +2 does not
HOT_CLIMATE_DESIGN_C = 38.0  # Valencia 42 passes; Tallinn 28 / Helsinki 30 do not
DISTRICT_HEATING_MIN_SHARE = 0.3  # Tallinn/Helsinki 0.9 pass; Valencia 0.0 does not


@dataclass(frozen=True)
class ApplicabilityResult:
    applicable: bool
    reason: str | None = None


class ApplicabilityError(Exception):
    """Raised by `api.registry.build_context` for a (scenario_id, city_id) pair `evaluate` rejects,
    unless the caller passed `force=True`. `api.routes_runs.create_run` catches this and returns a
    422 with `.reason`."""

    def __init__(self, scenario_id: str, city_id: str, reason: str) -> None:
        self.scenario_id = scenario_id
        self.city_id = city_id
        self.reason = reason
        super().__init__(f"{scenario_id!r} is not applicable to city {city_id!r}: {reason}")


@dataclass(frozen=True)
class PresetApplicability:
    """`requires`/`title_for` take this city's raw `city_meta()` dict, not a loaded `domain.City`
    -- applicability is checked by `GET /scenarios?city_id=` without ever loading/building that
    city's twin, so it must work from the cheap JSON dict alone.

    `temperature_design_key` ("design_cold_c" or "design_hot_c", or `None`) names the `climate`
    key this preset's whole flat `weather_series_c` should be replaced with, for a preset like
    `tallinn_coldsnap` whose builder bakes in one city's constant regardless of which city's cells
    it runs against -- `api.registry.build_context` applies this via `temperature_override_c`."""

    requires: Callable[[dict], ApplicabilityResult]
    temperature_design_key: str | None = None
    title_for: Callable[[dict], str | None] | None = None  # None return = no override, use default


def _climate(city_meta: dict) -> dict:
    return city_meta.get("climate") or {}


def _energy(city_meta: dict) -> dict:
    return city_meta.get("energy_system") or {}


def _city_label(city_meta: dict) -> str:
    return city_meta.get("name") or city_meta.get("id") or "this city"


def _always_applicable(_city_meta: dict) -> ApplicabilityResult:
    return ApplicabilityResult(True)


def _requires_cold_climate(city_meta: dict) -> ApplicabilityResult:
    design_cold_c = _climate(city_meta).get("design_cold_c")
    if design_cold_c is None:
        return ApplicabilityResult(True)  # no profile at all -- fail open, don't silently hide it
    if design_cold_c <= COLD_CLIMATE_DESIGN_C:
        return ApplicabilityResult(True)
    return ApplicabilityResult(
        False,
        f"{_city_label(city_meta)}'s winter design temperature ({design_cold_c:.0f} °C) is "
        f"not a cold-climate design condition (threshold {COLD_CLIMATE_DESIGN_C:.0f} °C) -- a "
        "Tallinn-style cold snap is not a realistic hazard here.",
    )


def _requires_hot_climate(city_meta: dict) -> ApplicabilityResult:
    design_hot_c = _climate(city_meta).get("design_hot_c")
    if design_hot_c is None:
        return ApplicabilityResult(True)
    if design_hot_c >= HOT_CLIMATE_DESIGN_C:
        return ApplicabilityResult(True)
    return ApplicabilityResult(
        False,
        f"{_city_label(city_meta)}'s summer design temperature ({design_hot_c:.0f} °C) does "
        f"not reach a severe-heatwave design condition here (threshold {HOT_CLIMATE_DESIGN_C:.0f} "
        "°C).",
    )


def _requires_district_heating(city_meta: dict) -> ApplicabilityResult:
    share = _energy(city_meta).get("district_heating_share")
    if share is None:
        return ApplicabilityResult(True)
    if share >= DISTRICT_HEATING_MIN_SHARE:
        return ApplicabilityResult(True)
    return ApplicabilityResult(
        False,
        f"{_city_label(city_meta)}'s district-heating share ({share:.0%}) is below the "
        f"{DISTRICT_HEATING_MIN_SHARE:.0%} threshold this preset assumes -- there is no district-"
        "heat network here for a loss to meaningfully affect.",
    )


def _requires_city_id(*allowed: str, because: str) -> Callable[[dict], ApplicabilityResult]:
    def _check(city_meta: dict) -> ApplicabilityResult:
        if city_meta.get("id") in allowed:
            return ApplicabilityResult(True)
        return ApplicabilityResult(False, f"{_city_label(city_meta)}: {because}")

    return _check


def _coldsnap_title(city_meta: dict) -> str | None:
    design_cold_c = _climate(city_meta).get("design_cold_c")
    if design_cold_c is None:
        return None
    return f"Cold snap ({design_cold_c:.0f} °C)"


def _heatwave_title(city_meta: dict) -> str | None:
    design_hot_c = _climate(city_meta).get("design_hot_c")
    if design_hot_c is None:
        return None
    return f"Heatwave ({design_hot_c:.0f} °C)"


def _strike_title(city_meta: dict) -> str | None:
    if city_meta.get("id") == "valencia":
        return "Substation strikes (doctrine test, no real strike history)"
    return None


def _interconnector_title(city_meta: dict) -> str | None:
    names = _energy(city_meta).get("interconnectors")
    if not names:
        return None
    # S8 pilot fix round 2 item 13: a colon, not wrapping parens -- Valencia's own interconnector
    # name is itself parenthesised ("France-Spain interconnection (INELFE)"), which produced a
    # nested-parens title ("Interconnector loss (France-Spain interconnection (INELFE))").
    return f"Interconnector loss: {' / '.join(names)}"


def _storm_reason(city_meta: dict) -> ApplicabilityResult:
    if city_meta.get("id") == "valencia":
        return ApplicabilityResult(
            False,
            "Valencia's Mediterranean climate does not see Baltic-style multi-day wind storms in "
            "this pattern -- use the dana_flood preset instead.",
        )
    return ApplicabilityResult(True)


PRESET_APPLICABILITY: dict[str, PresetApplicability] = {
    "tallinn_coldsnap": PresetApplicability(
        requires=_requires_cold_climate,
        temperature_design_key="design_cold_c",
        title_for=_coldsnap_title,
    ),
    "chp_loss": PresetApplicability(
        # chp_loss (library.py) returns tallinn_coldsnap(city) unchanged (documented proxy) -- it
        # needs both the same cold-climate requirement and the same temperature override.
        requires=_requires_district_heating,
        temperature_design_key="design_cold_c",
    ),
    "lviv_strike": PresetApplicability(requires=_always_applicable, title_for=_strike_title),
    "valencia_blackout": PresetApplicability(requires=_always_applicable),
    "cyber_scada": PresetApplicability(requires=_always_applicable),
    "estlink_import_cap": PresetApplicability(
        requires=_requires_city_id(
            "tallinn", because="this preset is the sourced EstLink 2 (2024-12-25) instance; "
            "see interconnector_loss for a generic per-city interconnector-loss preset."
        )
    ),
    "storm_multiday": PresetApplicability(requires=_storm_reason),
    "aging_cable": PresetApplicability(requires=_always_applicable),
    "interconnector_loss": PresetApplicability(
        requires=_always_applicable, title_for=_interconnector_title
    ),
    "heatwave": PresetApplicability(
        # No temperature_design_key: `library_climate.heatwave` already reads design_hot_c off
        # the running city itself (it needs the city's climate profile anyway, to raise a clear
        # error if called for a city applicability should have already excluded).
        requires=_requires_hot_climate,
        title_for=_heatwave_title,
    ),
    "dana_flood": PresetApplicability(
        requires=_requires_city_id(
            "valencia", because="this preset is anchored to the 2024-10-29 DANA flood's specific "
            "geography (Turia riverbed / Poyo ravine catchment) and has no documented equivalent "
            "elsewhere."
        )
    ),
}


def check_applicability(scenario_id: str, city_meta: dict) -> ApplicabilityResult:
    spec = PRESET_APPLICABILITY.get(scenario_id)
    if spec is None:
        return ApplicabilityResult(True)
    return spec.requires(city_meta)


def parameterised_title(scenario_id: str, city_meta: dict, default_title: str | None = None) -> str | None:
    spec = PRESET_APPLICABILITY.get(scenario_id)
    if spec is None or spec.title_for is None:
        return default_title
    override = spec.title_for(city_meta)
    return override if override is not None else default_title


# --- public, city_id-keyed API (api.registry/routes call these; they load city_meta themselves so
# a caller never has to) ----------------------------------------------------------------------


def evaluate(scenario_id: str, city_id: str) -> tuple[bool, str | None]:
    """`(applicable, reason)` for this (scenario_id, city_id) pair -- `reason` is `None` iff
    `applicable` is `True`."""
    result = check_applicability(scenario_id, _load_city_meta(city_id))
    return result.applicable, result.reason


def parameterise(scenario_id: str, city_id: str) -> dict:
    """City-specific overrides for `api.registry.scenario_description` to lay over the default
    `SCENARIO_TITLES` entry. Only ever has a `"title"` key today; `{}` means no override."""
    title = parameterised_title(scenario_id, _load_city_meta(city_id))
    return {"title": title} if title is not None else {}


def temperature_override_c(scenario_id: str, city_id: str) -> float | None:
    """This preset's whole `weather_series_c` should be replaced with `city_id`'s own design
    temperature (`PresetApplicability.temperature_design_key`), or `None` if this preset either
    has no temperature override or already parameterises its own temperature internally (e.g.
    `library_climate.heatwave`, which reads the city's `design_hot_c` itself)."""
    spec = PRESET_APPLICABILITY.get(scenario_id)
    if spec is None or spec.temperature_design_key is None:
        return None
    return _climate(_load_city_meta(city_id)).get(spec.temperature_design_key)
