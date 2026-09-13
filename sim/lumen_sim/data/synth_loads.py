"""Synthetic per-site demand profiles at 15-minute resolution, split essential vs comfort.

Sites have no `floor_area_m2` from the OSM pipeline (S1's POI query uses `out center`, so way
geometry -- and hence floor area -- is unavailable). This module estimates a floor area per site
kind, applies a kW/m^2 intensity and a daily activity shape, layers a winter season multiplier and
an electrified-heating term on top, then splits the result into an "essential" share (the minimum
draw that must survive a blackout -- circulation pumps, fridges, life-safety systems) and a
"comfort" share (everything above that). See docs/DATA.md for the assumption tables and sources.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from lumen_sim.domain import Cell, Site, Tier

# Floor area (m^2) per site kind, per S2 brief + PLAN.md data-source assumptions. Kinds not
# listed here (civic/emergency buildings the brief did not enumerate) fall back to
# `_DEFAULT_FLOOR_AREA_M2` -- documented as an extension in docs/DATA.md.
FLOOR_AREA_M2_BY_KIND: dict[str, float] = {
    "hospital": 15_000.0,
    "school": 4_000.0,
    "supermarket": 2_500.0,
    "pharmacy": 200.0,
    "fuel": 300.0,
    "telecom": 50.0,
    "industrial": 3_000.0,
    "community_centre": 1_500.0,
    "nursing_home": 3_000.0,
    "sports_hall": 2_000.0,
    "fire_station": 800.0,
    "police": 800.0,
    "ambulance_station": 500.0,
    "wastewater_plant": 2_000.0,
    "water_works": 2_000.0,
    "pumping_station": 500.0,
    "commercial": 300.0,
    "other": 300.0,
    "resilience_centre": 4_000.0,
    "shelter": 1_500.0,  # M3: matches the community_centre profile an activated shelter uses
}
_DEFAULT_FLOOR_AREA_M2 = 300.0

# Kinds with no metered demand of their own in this model (opaque defence sites report no detail;
# shelters have no baseline load until activated; chargers are dispatched as DER, not as load).
_ZERO_DEMAND_KINDS = frozenset({"defence", "charger", "shelter"})

# Civil-protection nodes are equipment, not floor area: an EE-ALARM siren point and an ESTER (TETRA)
# relay each draw a small, constant, wholly-essential load -- which is exactly why both carry their
# own battery (M4, `synth_fleet.build_t0d_backup_batteries`). A zero load here would make that
# battery, and the T0-D survival clock it drives, meaningless. Both figures are documented
# assumptions (an electronic siren array's standby draw; a TETRA base station with rectifiers),
# not sourced measurements -- see docs/DATA.md.
FIXED_ESSENTIAL_KW_BY_KIND: dict[str, float] = {
    "siren_synthetic": 0.5,
    "ester_radio": 3.0,
}

# kW per m^2 baseline intensity by kind. Hospital is high (24/7 clinical + HVAC load); telecom and
# civil-protection nodes are low (equipment racks, not floor-area-driven).
KW_PER_M2_BY_KIND: dict[str, float] = {
    "hospital": 0.25,
    "school": 0.03,
    "supermarket": 0.05,
    "pharmacy": 0.04,
    "fuel": 0.03,
    "telecom": 0.05,
    "industrial": 0.04,
    "community_centre": 0.03,
    "nursing_home": 0.035,
    "sports_hall": 0.03,
    "fire_station": 0.02,
    "police": 0.02,
    "ambulance_station": 0.02,
    "wastewater_plant": 0.03,
    "water_works": 0.03,
    "pumping_station": 0.03,
    "commercial": 0.03,
    "other": 0.02,
    "resilience_centre": 0.03,
}
_DEFAULT_KW_PER_M2 = 0.02
RESIDENTIAL_KW_PER_M2 = 0.02
RESIDENTIAL_M2_PER_PERSON = 30.0

# --- F1: essential vs comfort split -------------------------------------------------------
# Fraction of a kind's total demand that must survive a blackout (circulation pumps, fridges,
# life-safety/comms equipment) -- the rest is "comfort" (extra heating margin, lighting, discretionary
# load) and is shed first. Any T0-D site is 100% essential regardless of kind (tier override, see
# `essential_fraction`) -- supervisor-specified values marked; the rest are documented extensions.
ESSENTIAL_FRACTION_BY_KIND: dict[str, float] = {
    "hospital": 0.40,  # brief
    "water_works": 1.00,  # brief
    "wastewater_plant": 1.00,  # brief
    "pumping_station": 1.00,  # brief
    "telecom": 1.00,  # brief
    "shelter": 0.60,  # brief
    "school": 0.60,  # brief ("school-as-shelter")
    "pharmacy": 0.50,  # brief
    "fuel": 0.50,  # brief
    "supermarket": 0.30,  # brief (cold chain)
    "residential": 0.20,  # brief
    "industrial": 0.05,  # brief
    "charger": 0.0,  # brief
    "community_centre": 0.60,  # extension: matches school-as-shelter reasoning
    "sports_hall": 0.60,  # extension: matches school-as-shelter reasoning
    "nursing_home": 0.50,  # extension: matches pharmacy (vulnerable-occupant care)
    "resilience_centre": 1.00,  # extension: T0-D anyway, listed for clarity
    "commercial": 0.20,  # extension: matches residential
    "other": 0.20,  # extension: matches residential
}
_DEFAULT_ESSENTIAL_FRACTION = 0.20


def essential_fraction(kind: str, tier: Tier) -> float:
    """Fraction of `kind`'s demand that is essential; any T0-D site is fully essential."""
    if tier is Tier.T0D:
        return 1.0
    return ESSENTIAL_FRACTION_BY_KIND.get(kind, _DEFAULT_ESSENTIAL_FRACTION)


@dataclass(frozen=True)
class TierDemand:
    """One tier's demand at one tick, split into essential and comfort kW."""

    essential_kw: float
    comfort_kw: float

    @property
    def total_kw(self) -> float:
        return self.essential_kw + self.comfort_kw


_ZERO_TIER_DEMAND = TierDemand(0.0, 0.0)


def _split(total_kw: float, kind: str, tier: Tier) -> TierDemand:
    frac = essential_fraction(kind, tier)
    essential_kw = total_kw * frac
    return TierDemand(essential_kw, total_kw - essential_kw)


# --- F3: heating electrification share -----------------------------------------------------
# Tallinn is ~90% district-heated, so only a minority of a building's heating load is actually
# electric; `elec_heat_share` scales the temperature-driven heating term accordingly. Per-city so
# Lviv/Valencia (different heating mixes) can override.
ELEC_HEAT_SHARE_BY_CITY: dict[str, dict[str, float]] = {
    "tallinn": {
        "residential": 0.15,
        "school": 0.10,
        "community_centre": 0.10,
        "hospital": 0.10,
        "supermarket": 0.05,
        "industrial": 0.05,
        "telecom": 0.0,
    },
}
_DEFAULT_ELEC_HEAT_SHARE = 0.10


def elec_heat_share(city_id: str, kind: str) -> float:
    """Fraction of `kind`'s heating load that is electric (vs. district heat) in `city_id`."""
    return ELEC_HEAT_SHARE_BY_CITY.get(city_id, {}).get(kind, _DEFAULT_ELEC_HEAT_SHARE)


# Heating sensitivity `k_heat` per kind, retuned for F3's explicit `elec_heat_share` factor (an
# earlier version folded "share x sensitivity" into one constant; now the share is separated out
# per-city, so k_heat is larger to compensate). Tuned against the real Tallinn snapshot so
# city-wide electrical demand at -25C lands at ~1.68x a 10C mild day (brief target: 1.6-1.9x,
# hard bound [1.3, 2.2] -- see `test_coldsnap_demand_ratio_is_within_sanity_bounds`).
K_HEAT_BY_KIND: dict[str, float] = {
    "hospital": 0.10,
    "school": 0.15,
    "supermarket": 0.10,
    "pharmacy": 0.08,
    "fuel": 0.06,
    "telecom": 0.02,
    "industrial": 0.15,
    "community_centre": 0.15,
    "nursing_home": 0.12,
    "sports_hall": 0.12,
    "fire_station": 0.08,
    "police": 0.08,
    "ambulance_station": 0.08,
    "wastewater_plant": 0.05,
    "water_works": 0.05,
    "pumping_station": 0.05,
    "commercial": 0.08,
    "other": 0.10,
    "residential": 0.16,
    "resilience_centre": 0.15,
}
_DEFAULT_K_HEAT = 0.10
HEATING_REFERENCE_TEMP_C = 18.0

# Small constant electrical draw for the district-heating substation's circulation pump, active
# below this outdoor temperature regardless of how much of the heat itself is electric.
DISTRICT_HEATING_PUMP_KW_PER_M2 = 0.003
DISTRICT_HEATING_PUMP_THRESHOLD_C = 5.0

_WINTER_MONTHS = frozenset({11, 12, 1, 2, 3})
WINTER_SEASON_MULTIPLIER = 1.15
SUMMER_SEASON_MULTIPLIER = 1.0


def season_multiplier(month: int) -> float:
    """Winter heating-share multiplier applied to every kind's baseline demand."""
    return WINTER_SEASON_MULTIPLIER if month in _WINTER_MONTHS else SUMMER_SEASON_MULTIPLIER


def heating_multiplier(kind: str, city_id: str, temp_c: float) -> float:
    """`1 + k_heat * elec_heat_share * max(0, 18 - T_out)`; flat (1.0) for a 0-share kind."""
    k_heat = K_HEAT_BY_KIND.get(kind, _DEFAULT_K_HEAT)
    share = elec_heat_share(city_id, kind)
    return 1.0 + k_heat * share * max(0.0, HEATING_REFERENCE_TEMP_C - temp_c)


def _pump_term_kw(floor_area_m2: float, temp_c: float) -> float:
    if temp_c >= DISTRICT_HEATING_PUMP_THRESHOLD_C:
        return 0.0
    return floor_area_m2 * DISTRICT_HEATING_PUMP_KW_PER_M2


def estimate_floor_area_m2(site: Site) -> float:
    """Estimated floor area for a site with no `floor_area_m2` from the OSM pipeline."""
    if site.floor_area_m2 is not None:
        return site.floor_area_m2
    return FLOOR_AREA_M2_BY_KIND.get(site.kind, _DEFAULT_FLOOR_AREA_M2)


def _daily_shape(kind: str, hour: int) -> float:
    """Multiplier (roughly centred on 1.0) for time-of-day activity, by site kind."""
    if kind == "hospital" or kind == "telecom" or kind == "wastewater_plant":
        return 1.0
    if kind in ("water_works", "pumping_station"):
        return 1.1 if 6 <= hour < 22 else 0.9
    if kind == "residential":
        if 18 <= hour < 23:
            return 1.4
        if 7 <= hour < 9:
            return 1.1
        if 0 <= hour < 6:
            return 0.5
        return 0.9
    if kind == "industrial":
        return 1.1 if 6 <= hour < 22 else 0.7
    if kind in _ZERO_DEMAND_KINDS:
        return 0.0
    # office/civic/retail/commercial default: daytime peak, quiet overnight.
    return 1.2 if 8 <= hour < 20 else 0.3


def _heated_kw(
    kind_for_shape: str, floor_area: float, hour: int, month: int, city_id: str, temp_c: float
) -> float:
    kw_per_m2 = KW_PER_M2_BY_KIND.get(kind_for_shape, _DEFAULT_KW_PER_M2)
    base = floor_area * kw_per_m2 * _daily_shape(kind_for_shape, hour) * season_multiplier(month)
    heated = base * heating_multiplier(kind_for_shape, city_id, temp_c) + _pump_term_kw(floor_area, temp_c)
    return max(0.0, heated)


def site_demand_kw(
    site: Site,
    tick_time: datetime,
    temp_c: float,
    city_id: str,
    activated_shelter_ids: frozenset[str] = frozenset(),
) -> TierDemand:
    """Essential/comfort demand for one site at `tick_time`, given outdoor temperature `temp_c`.

    Shelters carry zero demand unless their id is in `activated_shelter_ids` (occupied during an
    emergency), matching the brief's "shelter = 0 until activated".
    """
    fixed_kw = FIXED_ESSENTIAL_KW_BY_KIND.get(site.kind)
    if fixed_kw is not None:
        return TierDemand(fixed_kw, 0.0)

    if site.kind in _ZERO_DEMAND_KINDS:
        if site.kind != "shelter" or site.id not in activated_shelter_ids:
            return _ZERO_TIER_DEMAND
        kind_for_shape = "community_centre"  # occupied shelter behaves like a warm civic space
    else:
        kind_for_shape = site.kind

    floor_area = estimate_floor_area_m2(site)
    heated = _heated_kw(kind_for_shape, floor_area, tick_time.hour, tick_time.month, city_id, temp_c)
    return _split(heated, site.kind, site.tier)


def site_essential_peak_kw(site: Site, city_id: str, temp_c: float) -> float:
    """Max essential kW for `site` over a full day at a fixed `temp_c` -- used to size backup
    gensets (F2): sized to the worst-case essential draw, not an average.
    """
    probe_date = datetime(2026, 1, 1)
    return max(
        site_demand_kw(site, probe_date.replace(hour=h), temp_c, city_id).essential_kw for h in range(24)
    )


def residential_demand_kw(population: int, tick_time: datetime, temp_c: float, city_id: str) -> TierDemand:
    """Aggregate residential demand for `population` people in one cell."""
    floor_area = population * RESIDENTIAL_M2_PER_PERSON
    kw_per_m2 = RESIDENTIAL_KW_PER_M2
    shape = _daily_shape("residential", tick_time.hour)
    base = floor_area * kw_per_m2 * shape * season_multiplier(tick_time.month)
    heated = base * heating_multiplier("residential", city_id, temp_c) + _pump_term_kw(floor_area, temp_c)
    heated = max(0.0, heated)
    return _split(heated, "residential", Tier.T3)


def cell_demand_kw(
    cell: Cell,
    sites: Iterable[Site],
    tick_time: datetime,
    temp_c: float,
    city_id: str,
    activated_shelter_ids: frozenset[str] = frozenset(),
) -> dict[Tier, TierDemand]:
    """Sums per-site demand (by tier) for one cell, plus its population's residential (T3) load."""
    demand_by_tier: dict[Tier, TierDemand] = dict.fromkeys(Tier, _ZERO_TIER_DEMAND)
    for site in sites:
        if site.cell_id != cell.id:
            continue
        d = site_demand_kw(site, tick_time, temp_c, city_id, activated_shelter_ids)
        existing = demand_by_tier[site.tier]
        demand_by_tier[site.tier] = TierDemand(
            existing.essential_kw + d.essential_kw, existing.comfort_kw + d.comfort_kw
        )
    residential = residential_demand_kw(cell.population_estimate, tick_time, temp_c, city_id)
    existing = demand_by_tier[Tier.T3]
    demand_by_tier[Tier.T3] = TierDemand(
        existing.essential_kw + residential.essential_kw, existing.comfort_kw + residential.comfort_kw
    )
    return demand_by_tier
