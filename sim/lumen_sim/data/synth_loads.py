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

from lumen_sim.data.loaders import InvalidCityIdError, city_meta
from lumen_sim.domain import Cell, Site, Tier


def _city_energy_system(city_id: str) -> dict:
    """This city's `city.json` `energy_system` dict, or `{}` for a city with no committed pack at
    all (a test fixture's made-up city id, or a malformed one) -- `elec_heat_share`/
    `cooling_penetration` (S8 pilot fix round 2 item 5) fall through to their own defaults in that
    case, exactly as before this function existed."""
    try:
        return city_meta(city_id).get("energy_system") or {}
    except (FileNotFoundError, InvalidCityIdError):
        return {}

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
    # S8 transport hubs (docs/API.md "Transport hubs in the site registry")
    "airport": 20_000.0,  # Lennart Meri terminal building, illustrative
    "port": 5_000.0,  # one A/B/D terminal building
    "rail_station": 3_000.0,  # Balti jaam / Ülemiste-scale station building
    "bus": 1_500.0,  # bus terminal building
    "tram_depot": 4_000.0,  # depot/maintenance hall, industrial-scale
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
    # S8 transport hubs
    "airport": 0.06,  # terminal HVAC/lighting/security systems -- higher than a school, below a hospital
    "port": 0.04,
    "rail_station": 0.03,
    "bus": 0.03,
    "tram_depot": 0.04,  # matches industrial (maintenance/traction facility)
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
    # S8 transport hubs (airport/port are T0-D anyway -- tier override makes these moot, listed
    # for clarity like resilience_centre above; rail_station/bus are T1, tram_depot is T4)
    "airport": 1.00,
    "port": 1.00,
    "rail_station": 0.60,  # extension: matches school-as-shelter reasoning (warm public building)
    "bus": 0.50,  # extension: matches pharmacy-ish -- waiting areas need heat/light, not full service
    "tram_depot": 0.10,  # extension: matches industrial-ish traction/maintenance load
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
#
# S8 pilot round 3 (docs/briefs/S8-pilot-scenarios.md item 3): Helsinki and Valencia used to fall
# through to `_DEFAULT_ELEC_HEAT_SHARE` silently -- a Nordic district-heated capital and a
# Mediterranean city with almost no district heating at all were treated identically. Sourcing
# (docs/DATA.md "Per-city heating shares"):
#   - Helsinki: Helen (the city's own heat utility) reports district heating covers "more than 90
#     percent" of the city's heating -- at least as district-heat-dominant as Tallinn, so the
#     residential share here is set slightly below Tallinn's rather than above it. Non-residential
#     kinds mirror Tallinn's pattern (same district-heat-dominant network) scaled down to match.
#   - Valencia: Spain's Mediterranean coast has essentially no district heating network and a mild
#     winter (design_cold_c a few degrees above freezing, see `city.json`), so what heating exists
#     is overwhelmingly individual electric-resistance or heat-pump units, not gas/district
#     central heating common further north. No authoritative Valencia-city-level split was found
#     in this round's research (IDAE/Statistics Spain publish national, not city-level, figures) --
#     these are documented assumptions, not sourced measurements, distinct from the Helsinki row.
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
    "helsinki": {  # sourced: Helen district-heating share >90% (docs/DATA.md)
        "residential": 0.10,
        "school": 0.08,
        "community_centre": 0.08,
        "hospital": 0.08,
        "supermarket": 0.04,
        "industrial": 0.04,
        "telecom": 0.0,
    },
    "valencia": {  # assumption: little/no district heating, heating is mostly electric (docs/DATA.md)
        "residential": 0.55,
        "school": 0.45,
        "community_centre": 0.45,
        "hospital": 0.30,  # hospitals more likely to run gas/oil central plant even here
        "supermarket": 0.30,
        "industrial": 0.20,
        "telecom": 0.0,
    },
}
_DEFAULT_ELEC_HEAT_SHARE = 0.10


def elec_heat_share(city_id: str, kind: str) -> float:
    """Fraction of `kind`'s heating load that is electric (vs. district heat) in `city_id`.

    S8 pilot fix round 2 item 5: `ELEC_HEAT_SHARE_BY_CITY` only ever had entries for Tallinn/
    Helsinki/Valencia, so a fourth city (a real committed pack with its own sourced `city.json`
    `energy_system.electric_heating_share`) silently fell through to the flat, city-agnostic
    `_DEFAULT_ELEC_HEAT_SHARE` -- the profile was written but never read. Tallinn/Helsinki/Valencia
    are unaffected (parity test stays green): every `kind` they care about is already listed in
    `ELEC_HEAT_SHARE_BY_CITY`, so the per-kind dict always wins for them before the profile is even
    consulted. `city.json`'s `electric_heating_share` is one city-wide figure, not per-kind, so it
    is used uniformly for every kind not already in the per-kind dict -- better than the generic
    default, not a claim that every kind shares one real sensitivity."""
    per_kind = ELEC_HEAT_SHARE_BY_CITY.get(city_id, {})
    if kind in per_kind:
        return per_kind[kind]
    profile_share = _city_energy_system(city_id).get("electric_heating_share")
    return profile_share if profile_share is not None else _DEFAULT_ELEC_HEAT_SHARE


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
_SUMMER_MONTHS = frozenset({6, 7, 8, 9})
WINTER_SEASON_MULTIPLIER = 1.15
SUMMER_SEASON_MULTIPLIER = 1.0
_DEFAULT_PEAK_SEASON = "winter"


def _peak_season_months(peak_season: str) -> frozenset[int]:
    return _SUMMER_MONTHS if peak_season == "summer" else _WINTER_MONTHS


def season_multiplier(month: int, city_id: str = "tallinn") -> float:
    """Demand multiplier for `month`, boosted in `city_id`'s own peak season (`city.json`'s
    `energy_system.typical_peak_season`, defaulting to `"winter"` for a city with no profile).

    S8 pilot fix round 2 item 8: this used to be a flat winter-heating boost applied to every city
    regardless of climate -- Valencia's own peak season is summer (cooling load), so its `heatwave`
    preset was running at the LOWER `SUMMER_SEASON_MULTIPLIER` even though summer is exactly when
    Valencia's demand actually peaks. `city_id` defaults to `"tallinn"` (winter peak, unchanged) so
    every pre-existing call site not yet threading a real city id keeps its old behaviour."""
    peak_season = _city_energy_system(city_id).get("typical_peak_season", _DEFAULT_PEAK_SEASON)
    peak_months = _peak_season_months(peak_season)
    return WINTER_SEASON_MULTIPLIER if month in peak_months else SUMMER_SEASON_MULTIPLIER


def heating_multiplier(kind: str, city_id: str, temp_c: float) -> float:
    """`1 + k_heat * elec_heat_share * max(0, 18 - T_out)`; flat (1.0) for a 0-share kind."""
    k_heat = K_HEAT_BY_KIND.get(kind, _DEFAULT_K_HEAT)
    share = elec_heat_share(city_id, kind)
    return 1.0 + k_heat * share * max(0.0, HEATING_REFERENCE_TEMP_C - temp_c)


# --- S8 pilot round 3: cooling response (docs/briefs/S8-pilot-scenarios.md item 2) ----------
# The load model had a heating response but no cooling response at all: `season_multiplier` is a
# flat 1.0 in summer regardless of how hot it actually gets, so a Valencia heatwave never raised
# demand -- a hospital/supermarket/data-room/home under 40 degC air conditioning load looked
# identical to one at a mild 22 degC. `cooling_multiplier` fills that gap the same shape
# `heating_multiplier` uses (a linear ramp past a reference temperature, scaled by how much of
# that kind's cooling load is actually electric/AC-driven in this city), so the two combine as a
# single climate multiplier with no cross-term: at or below `COOLING_REFERENCE_TEMP_C` this is
# exactly 1.0 for every kind and every city, by construction (`max(0.0, temp_c - 22.0)` is exactly
# `0.0`), which is what keeps every existing Tallinn scenario -- none of which goes above 20 degC --
# bit-identical (`test_cooling_multiplier_is_exactly_one_at_or_below_22c_for_every_kind`).
COOLING_REFERENCE_TEMP_C = 22.0

# Cooling sensitivity per kind: how much a fully-air-conditioned building's demand rises per degree
# above the reference temperature. Cold-chain refrigeration (supermarket) and always-on server-room
# cooling (telecom) rise faster with heat than a home's room AC does -- documented assumptions
# (docs/DATA.md), not measured. Kinds not listed use `_DEFAULT_K_COOL` (a mild AC response for
# generic commercial/civic buildings) rather than zero, so a hot day still costs *something*
# everywhere cooling penetration is nonzero, just less than the four kinds the brief calls out.
#
# Calibrated against two sourced Spanish demand figures (docs/DATA.md "Cooling-demand sanity
# check"): national electricity demand rose ~14% comparing a Tuesday before vs. during the Jul 2025
# heatwave (Ember/AleaSoft analysis of REE data), and air conditioning has been estimated at roughly
# a third of Madrid's summer peak load (older, Madrid-specific study). A single fully-AC-penetrated
# building swinging harder than the *national, all-consumption-blended* 14% figure is expected, so
# the sanity test's (1.0, 1.5] band is anchored above that national number, not equal to it. An
# earlier pass used sensitivities an order of magnitude too high (a Valencia hospital tripled its
# demand in the heat, nothing like either figure) and was rescaled to the values below, which land a
# Valencia hospital's 40 degC-vs-22 degC ratio at ~1.32x --
# `test_valencia_heatwave_demand_ratio_is_within_sanity_bounds`.
K_COOL_BY_KIND: dict[str, float] = {
    "hospital": 0.018,  # clinical-space cooling redundancy
    "supermarket": 0.025,  # refrigeration/cold-chain compressor load rises sharply with ambient heat
    "telecom": 0.015,  # server/equipment-room cooling, thermostatically driven
    "residential": 0.010,  # room AC/heat-pump cooling, lower duty cycle than commercial refrigeration
}
_DEFAULT_K_COOL = 0.008

# Fraction of `kind`'s sites/floor-area in `city_id` that actually has cooling equipment at all --
# the other half of `cooling_multiplier`'s two-factor design (sensitivity x how much of the building
# stock can even respond). Tallinn/Helsinki are cool-climate cities with low AC penetration outside
# always-on equipment rooms; Valencia's Mediterranean/hot-summer climate makes AC near-universal in
# commercial/clinical space and common in homes. All documented assumptions -- see docs/DATA.md for
# the household AC-penetration figures that could be found (Spain has published national estimates;
# Estonia/Finland's are markedly lower and less consistently published, per the research this round
# did) and why hospital/supermarket/telecom are pinned high everywhere regardless of climate (cold
# chain and clinical/server cooling are not optional even in a cold country).
COOLING_PENETRATION_BY_CITY: dict[str, dict[str, float]] = {
    "tallinn": {"hospital": 0.90, "supermarket": 0.95, "telecom": 1.0, "residential": 0.05},
    "helsinki": {"hospital": 0.90, "supermarket": 0.95, "telecom": 1.0, "residential": 0.08},
    "valencia": {"hospital": 0.98, "supermarket": 0.98, "telecom": 1.0, "residential": 0.40},
}
_DEFAULT_COOLING_PENETRATION = 0.15


def cooling_penetration(city_id: str, kind: str) -> float:
    """Fraction of `kind`'s demand in `city_id` that is served by cooling equipment at all.

    S8 pilot fix round 2 item 5: same profile-first, module-dict-first-for-known-cities ordering as
    `elec_heat_share` -- `city.json`'s `energy_system.cooling_penetration` is already per-kind
    (unlike `electric_heating_share`), so a fourth city's own sourced figure is read directly, kind
    for kind, when a kind is not already in `COOLING_PENETRATION_BY_CITY`. Tallinn/Helsinki/Valencia
    are unaffected: every kind they care about is already listed there."""
    per_kind = COOLING_PENETRATION_BY_CITY.get(city_id, {})
    if kind in per_kind:
        return per_kind[kind]
    profile_penetration = _city_energy_system(city_id).get("cooling_penetration") or {}
    if kind in profile_penetration:
        return profile_penetration[kind]
    return _DEFAULT_COOLING_PENETRATION


def cooling_multiplier(kind: str, city_id: str, temp_c: float) -> float:
    """`1 + k_cool * penetration * max(0, T_out - 22)`; flat (1.0) at or below the reference
    temperature for every kind/city -- see the module-level comment above for why that is the
    parity guarantee every pre-existing (cool-climate) scenario relies on."""
    k_cool = K_COOL_BY_KIND.get(kind, _DEFAULT_K_COOL)
    penetration = cooling_penetration(city_id, kind)
    return 1.0 + k_cool * penetration * max(0.0, temp_c - COOLING_REFERENCE_TEMP_C)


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


def _climate_multiplier(kind: str, city_id: str, temp_c: float) -> float:
    """Heating and cooling never both deviate from 1.0 at the same temperature (heating's ramp
    starts at 18 degC going down, cooling's at 22 degC going up), so multiplying them together has
    no cross-term to worry about -- one factor is always exactly 1.0."""
    return heating_multiplier(kind, city_id, temp_c) * cooling_multiplier(kind, city_id, temp_c)


def _heated_kw(
    kind_for_shape: str, floor_area: float, hour: int, month: int, city_id: str, temp_c: float
) -> float:
    kw_per_m2 = KW_PER_M2_BY_KIND.get(kind_for_shape, _DEFAULT_KW_PER_M2)
    base = floor_area * kw_per_m2 * _daily_shape(kind_for_shape, hour) * season_multiplier(month, city_id)
    climate = base * _climate_multiplier(kind_for_shape, city_id, temp_c)
    return max(0.0, climate + _pump_term_kw(floor_area, temp_c))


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
    base = floor_area * kw_per_m2 * shape * season_multiplier(tick_time.month, city_id)
    climate = base * _climate_multiplier("residential", city_id, temp_c)
    heated = max(0.0, climate + _pump_term_kw(floor_area, temp_c))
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
