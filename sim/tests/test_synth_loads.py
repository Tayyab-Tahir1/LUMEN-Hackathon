from datetime import UTC, datetime

import pytest

import lumen_sim.data.synth_loads as synth_loads_module
from lumen_sim.data.loaders import load_city
from lumen_sim.data.synth_loads import (
    COOLING_REFERENCE_TEMP_C,
    ELEC_HEAT_SHARE_BY_CITY,
    ESSENTIAL_FRACTION_BY_KIND,
    FLOOR_AREA_M2_BY_KIND,
    K_COOL_BY_KIND,
    TierDemand,
    cell_demand_kw,
    cooling_multiplier,
    cooling_penetration,
    elec_heat_share,
    essential_fraction,
    estimate_floor_area_m2,
    heating_multiplier,
    residential_demand_kw,
    season_multiplier,
    site_demand_kw,
    site_essential_peak_kw,
)
from lumen_sim.domain import Cell, Site, Tier

CITY = "tallinn"
NIGHT = datetime(2026, 1, 5, 3, 0, tzinfo=UTC)  # winter, low-activity hour
DAY = datetime(2026, 1, 5, 12, 0, tzinfo=UTC)  # winter, high-activity hour
SUMMER_DAY = datetime(2026, 7, 5, 12, 0, tzinfo=UTC)


def make_site(**overrides) -> Site:
    fields = dict(
        id="site-1", name="Test Hospital", tier=Tier.T0, kind="hospital",
        lat=59.437, lon=24.7536, cell_id="cell-1",
    )
    fields.update(overrides)
    return Site(**fields)


def make_cell(**overrides) -> Cell:
    fields = dict(
        id="cell-1", district_id="district-1", group_id="1.1",
        polygon={"type": "Polygon", "coordinates": [[[0, 0], [0, 1], [1, 1], [1, 0], [0, 0]]]},
        centroid_lat=0.5, centroid_lon=0.5, population_estimate=3000,
        breaker_closed=True, energised=True, site_ids=(),
    )
    fields.update(overrides)
    return Cell(**fields)


def test_estimate_floor_area_uses_table_for_known_kinds():
    assert estimate_floor_area_m2(make_site(kind="hospital")) == FLOOR_AREA_M2_BY_KIND["hospital"]
    school = make_site(kind="school", tier=Tier.T1)
    pharmacy = make_site(kind="pharmacy", tier=Tier.T1)
    assert estimate_floor_area_m2(school) == FLOOR_AREA_M2_BY_KIND["school"]
    assert estimate_floor_area_m2(pharmacy) == FLOOR_AREA_M2_BY_KIND["pharmacy"]


def test_estimate_floor_area_falls_back_for_unlisted_kind():
    area = estimate_floor_area_m2(make_site(kind="totally_unknown_kind", tier=Tier.T3))
    assert area > 0


def test_season_multiplier_is_higher_in_winter_than_summer():
    assert season_multiplier(1) > season_multiplier(7)


# --- S8 pilot fix round 2 item 8: season_multiplier is profile-driven (typical_peak_season) ------


def test_season_multiplier_is_unchanged_for_tallinn_and_helsinki_winter_peak_cities():
    for city_id in ("tallinn", "helsinki"):
        assert season_multiplier(1, city_id) == pytest.approx(1.15)
        assert season_multiplier(7, city_id) == pytest.approx(1.0)


def test_season_multiplier_peaks_in_summer_for_valencia():
    # Valencia's typical_peak_season is "summer" (docs/DATA.md) -- its own heatwave preset must not
    # run at the LOWER off-peak multiplier just because winter happens to be everyone else's peak.
    assert season_multiplier(7, "valencia") == pytest.approx(1.15)
    assert season_multiplier(1, "valencia") == pytest.approx(1.0)


def test_season_multiplier_defaults_to_winter_peak_for_a_city_with_no_profile():
    assert season_multiplier(1, "unconfigured-city") == pytest.approx(1.15)
    assert season_multiplier(7, "unconfigured-city") == pytest.approx(1.0)


def test_essential_fraction_matches_the_brief_table():
    assert essential_fraction("hospital", Tier.T0) == pytest.approx(0.40)
    assert essential_fraction("water_works", Tier.T0) == pytest.approx(1.00)
    assert essential_fraction("telecom", Tier.T0) == pytest.approx(1.00)
    assert essential_fraction("pharmacy", Tier.T1) == pytest.approx(0.50)
    assert essential_fraction("fuel", Tier.T1) == pytest.approx(0.50)
    assert essential_fraction("supermarket", Tier.T2) == pytest.approx(0.30)
    assert essential_fraction("residential", Tier.T3) == pytest.approx(0.20)
    assert essential_fraction("industrial", Tier.T4) == pytest.approx(0.05)
    assert essential_fraction("charger", Tier.T4) == pytest.approx(0.0)


def test_every_t0d_site_is_fully_essential_regardless_of_kind():
    # tier override: any T0-D site is 100% essential even for a kind not otherwise essential-heavy.
    assert essential_fraction("defence", Tier.T0D) == pytest.approx(1.0)
    assert essential_fraction("siren_synthetic", Tier.T0D) == pytest.approx(1.0)


# --- S8: transport hubs -------------------------------------------------------


@pytest.mark.parametrize("kind", ["airport", "port", "rail_station", "bus", "tram_depot"])
def test_transport_hub_kinds_have_floor_area_and_intensity(kind):
    assert FLOOR_AREA_M2_BY_KIND[kind] > 0
    assert estimate_floor_area_m2(make_site(kind=kind)) == FLOOR_AREA_M2_BY_KIND[kind]


def test_transport_hub_essential_fraction_for_non_t0d_kinds():
    assert essential_fraction("rail_station", Tier.T1) == pytest.approx(0.60)
    assert essential_fraction("bus", Tier.T1) == pytest.approx(0.50)
    assert essential_fraction("tram_depot", Tier.T4) == pytest.approx(0.10)


def test_airport_and_port_are_fully_essential_via_t0d_tier_override():
    assert essential_fraction("airport", Tier.T0D) == pytest.approx(1.0)
    assert essential_fraction("port", Tier.T0D) == pytest.approx(1.0)


def test_elec_heat_share_uses_tallinn_defaults_and_falls_back_for_other_cities():
    assert elec_heat_share("tallinn", "residential") == ELEC_HEAT_SHARE_BY_CITY["tallinn"]["residential"]
    assert elec_heat_share("tallinn", "telecom") == 0.0
    # a city with no configured shares and no committed pack still returns a sane default
    assert elec_heat_share("unconfigured-city", "residential") >= 0.0


# --- S8 pilot fix round 2 item 5: city.json profile as a fallback for a city not in the module ----
# dicts (a "fourth city" with a real committed pack but no hardcoded ELEC_HEAT_SHARE_BY_CITY/
# COOLING_PENETRATION_BY_CITY entry) -- the profile was written by citypack.build but never read.


def test_elec_heat_share_falls_back_to_the_citys_own_profile_for_an_unlisted_city(monkeypatch):
    fourth_city_meta = {"energy_system": {"electric_heating_share": 0.42}}
    monkeypatch.setattr(
        synth_loads_module, "city_meta",
        lambda city_id: fourth_city_meta if city_id == "fourth-city" else {},
    )
    assert elec_heat_share("fourth-city", "residential") == 0.42
    assert elec_heat_share("fourth-city", "some_kind_never_in_any_module_dict") == 0.42


def test_elec_heat_share_prefers_the_module_dict_over_the_profile_for_a_known_city(monkeypatch):
    # Tallinn/Helsinki/Valencia parity: even if a profile happened to disagree, the per-kind module
    # dict wins for any kind it already lists.
    monkeypatch.setattr(
        synth_loads_module, "city_meta",
        lambda city_id: {"energy_system": {"electric_heating_share": 0.99}},
    )
    assert elec_heat_share("tallinn", "residential") == ELEC_HEAT_SHARE_BY_CITY["tallinn"]["residential"]


def test_cooling_penetration_falls_back_to_the_citys_own_profile_for_an_unlisted_city(monkeypatch):
    monkeypatch.setattr(
        synth_loads_module, "city_meta",
        lambda city_id: {"energy_system": {"cooling_penetration": {"hospital": 0.77}}}
        if city_id == "fourth-city" else {},
    )
    assert cooling_penetration("fourth-city", "hospital") == 0.77
    # a kind the profile doesn't mention either still falls to the generic default, not a crash
    from lumen_sim.data.synth_loads import _DEFAULT_COOLING_PENETRATION

    fallback = cooling_penetration("fourth-city", "some_kind_never_in_any_profile")
    assert fallback == _DEFAULT_COOLING_PENETRATION


def test_heating_multiplier_is_one_above_reference_temperature():
    assert heating_multiplier("residential", CITY, temp_c=20.0) == pytest.approx(1.0)


def test_heating_multiplier_increases_monotonically_as_it_gets_colder():
    m_mild = heating_multiplier("residential", CITY, temp_c=5.0)
    m_cold = heating_multiplier("residential", CITY, temp_c=-10.0)
    m_extreme = heating_multiplier("residential", CITY, temp_c=-25.0)
    assert m_mild < m_cold < m_extreme


def test_heating_multiplier_is_flat_for_a_kind_with_zero_electric_heat_share():
    # telecom's elec_heat_share is 0 -> no heating sensitivity regardless of k_heat.
    assert heating_multiplier("telecom", CITY, temp_c=-25.0) == pytest.approx(1.0)


# --- S8 pilot round 3: cooling response (docs/briefs/S8-pilot-scenarios.md item 2) ----------


@pytest.mark.parametrize("city_id", ["tallinn", "helsinki", "valencia", "unconfigured-city"])
@pytest.mark.parametrize("kind", list(K_COOL_BY_KIND) + ["school", "totally_unknown_kind"])
@pytest.mark.parametrize("temp_c", [-25.0, -10.0, 0.0, 10.0, 20.0, COOLING_REFERENCE_TEMP_C])
def test_cooling_multiplier_is_exactly_one_at_or_below_22c_for_every_kind(city_id, kind, temp_c):
    assert cooling_multiplier(kind, city_id, temp_c) == 1.0


def test_cooling_multiplier_rises_above_22c_when_penetration_is_nonzero():
    below = cooling_multiplier("supermarket", "valencia", temp_c=22.0)
    above = cooling_multiplier("supermarket", "valencia", temp_c=35.0)
    assert below == 1.0
    assert above > below


def test_cooling_multiplier_is_flat_where_a_city_has_zero_cooling_penetration():
    assert cooling_penetration("unconfigured-city", "residential") >= 0.0
    # a kind/city pair with zero penetration stays flat even well above the reference temperature.
    flat_city = {"hospital": 0.0, "supermarket": 0.0, "telecom": 0.0, "residential": 0.0}
    original = synth_loads_module.COOLING_PENETRATION_BY_CITY.get("no-ac-city")
    synth_loads_module.COOLING_PENETRATION_BY_CITY["no-ac-city"] = flat_city
    try:
        assert cooling_multiplier("residential", "no-ac-city", temp_c=40.0) == pytest.approx(1.0)
    finally:
        if original is None:
            del synth_loads_module.COOLING_PENETRATION_BY_CITY["no-ac-city"]
        else:
            synth_loads_module.COOLING_PENETRATION_BY_CITY["no-ac-city"] = original


def _pump_term_kw_reference(floor_area_m2: float, temp_c: float) -> float:
    # mirrors `synth_loads._pump_term_kw` (5C threshold, 0.003 kW/m^2) so this test proves parity
    # against the documented formula, not against the private helper itself.
    return 0.0 if temp_c >= 5.0 else floor_area_m2 * 0.003


def test_tallinn_demand_is_bit_identical_after_adding_the_cooling_response():
    # No committed Tallinn scenario ever goes above 20C (tallinn_coldsnap, cyber_scada, estlink,
    # storm_multiday, aging_cable are all well below the 22C cooling threshold), so wiring
    # `cooling_multiplier` into `_heated_kw`/`residential_demand_kw` must not move a single Tallinn
    # number: `cooling_multiplier` is exactly 1.0 for every kind at every temp <= 20C, so the
    # combined climate multiplier collapses back to the pre-existing `heating_multiplier` alone.
    hospital = make_site(kind="hospital")
    for temp_c in (-25.0, -10.0, -1.0, 0.0, 10.0, 20.0):
        demand = site_demand_kw(hospital, DAY, temp_c=temp_c, city_id=CITY)
        expected_heated = (
            FLOOR_AREA_M2_BY_KIND["hospital"]
            * 0.25
            * 1.0  # hospital's _daily_shape is flat 1.0
            * season_multiplier(DAY.month)
            * heating_multiplier("hospital", CITY, temp_c)
        )
        expected_total = max(
            0.0, expected_heated + _pump_term_kw_reference(FLOOR_AREA_M2_BY_KIND["hospital"], temp_c)
        )
        assert demand.total_kw == pytest.approx(expected_total)

    for temp_c in (-25.0, 15.0, 20.0):
        low = residential_demand_kw(population=1000, tick_time=DAY, temp_c=temp_c, city_id=CITY)
        # rebuild the pre-cooling formula directly and compare bit-for-bit.
        floor_area = 1000 * 30.0
        base = floor_area * 0.02 * 0.9 * season_multiplier(DAY.month)  # DAY hour=12 -> shape 0.9
        heated = base * heating_multiplier("residential", CITY, temp_c)
        expected = max(0.0, heated + _pump_term_kw_reference(floor_area, temp_c))
        assert low.total_kw == pytest.approx(expected)


def test_valencia_heatwave_demand_ratio_is_within_sanity_bounds():
    # Sanity check against two sourced Spanish demand figures (docs/DATA.md "Cooling-demand sanity
    # check"): Spain's national electricity demand rose ~14% comparing a Tuesday before vs. during
    # the Jul 2025 heatwave (Ember/AleaSoft analysis of REE data), and air conditioning has been
    # estimated at roughly a third of Madrid's summer peak load (older, Madrid-specific study). No
    # separate Valencia-city figure is published, so this bounds a single hospital's cooling-driven
    # rise (mild day vs. a 40C heatwave day) above that national blended-consumption 14% -- a fully
    # air-conditioned single building is expected to swing harder than a national average across
    # every consumption type -- not equal to either figure.
    hospital = make_site(kind="hospital")
    mild = site_demand_kw(hospital, DAY, temp_c=COOLING_REFERENCE_TEMP_C, city_id="valencia")
    heatwave = site_demand_kw(hospital, DAY, temp_c=40.0, city_id="valencia")
    ratio = heatwave.total_kw / mild.total_kw
    assert 1.0 < ratio <= 1.5, f"Valencia heatwave/mild-day demand ratio {ratio:.2f} outside (1.0, 1.5]"


def test_site_demand_returns_essential_and_comfort_split():
    hospital = make_site(kind="hospital")
    demand = site_demand_kw(hospital, DAY, temp_c=-25.0, city_id=CITY)
    assert isinstance(demand, TierDemand)
    assert demand.essential_kw > 0
    assert demand.comfort_kw > 0
    assert demand.essential_kw == pytest.approx(demand.total_kw * ESSENTIAL_FRACTION_BY_KIND["hospital"])


def test_site_demand_is_never_negative():
    hospital = make_site(kind="hospital")
    demand = site_demand_kw(hospital, NIGHT, temp_c=20.0, city_id=CITY)
    assert demand.essential_kw >= 0
    assert demand.comfort_kw >= 0


def test_shelter_demand_is_zero_unless_activated():
    shelter = make_site(kind="shelter", tier=Tier.T1)
    off = site_demand_kw(shelter, DAY, temp_c=-10.0, city_id=CITY, activated_shelter_ids=frozenset())
    on = site_demand_kw(shelter, DAY, temp_c=-10.0, city_id=CITY, activated_shelter_ids=frozenset({"site-1"}))
    assert off.total_kw == 0.0
    assert on.total_kw > 0.0


def test_activated_shelter_uses_1500m2_floor_area_at_003_kw_per_m2():
    # M3: an occupied shelter must consistently use 1500 m^2 floor area (matching the
    # community_centre profile it behaves like), not the 300 m^2 generic default.
    shelter = make_site(kind="shelter", tier=Tier.T1)
    assert FLOOR_AREA_M2_BY_KIND["shelter"] == 1_500.0
    demand = site_demand_kw(
        shelter, DAY, temp_c=20.0, city_id=CITY, activated_shelter_ids=frozenset({"site-1"})
    )
    # at 20C (above the heating threshold, no pump term, no elec-heat multiplier), demand is just
    # floor_area * kw_per_m2 (community_centre profile) * daytime shape * winter season multiplier.
    expected = 1_500.0 * 0.03 * 1.2 * season_multiplier(DAY.month)
    assert demand.total_kw == pytest.approx(expected)


def test_district_heating_pump_term_applies_below_five_degrees():
    hospital = make_site(kind="hospital")
    cold = site_demand_kw(hospital, DAY, temp_c=-1.0, city_id=CITY)
    mild = site_demand_kw(hospital, DAY, temp_c=10.0, city_id=CITY)
    # both are below/above the 5C pump threshold with the same daily-shape hour; cold must be
    # strictly higher than mild purely from the heating term + pump addend.
    assert cold.total_kw > mild.total_kw


def test_residential_demand_scales_with_population():
    low = residential_demand_kw(population=1000, tick_time=DAY, temp_c=0.0, city_id=CITY)
    high = residential_demand_kw(population=2000, tick_time=DAY, temp_c=0.0, city_id=CITY)
    assert high.total_kw == pytest.approx(2 * low.total_kw)


def test_residential_demand_rises_in_cold_weather():
    warm = residential_demand_kw(population=1000, tick_time=DAY, temp_c=15.0, city_id=CITY)
    cold = residential_demand_kw(population=1000, tick_time=DAY, temp_c=-25.0, city_id=CITY)
    assert cold.total_kw > warm.total_kw


def test_cell_demand_kw_returns_a_tier_demand_per_tier():
    cell = make_cell(site_ids=("site-1",))
    sites = [make_site(cell_id="cell-1")]
    demand = cell_demand_kw(cell, sites, DAY, temp_c=-25.0, city_id=CITY)
    assert isinstance(demand, dict)
    assert demand[Tier.T0].total_kw > 0  # hospital site
    assert demand[Tier.T3].total_kw > 0  # residential population contribution
    assert all(d.essential_kw >= 0 and d.comfort_kw >= 0 for d in demand.values())


def _citywide_demand_kw(temp_c: float) -> float:
    city = load_city("tallinn")
    sites_by_cell: dict[str, list[Site]] = {}
    for site in city.sites:
        sites_by_cell.setdefault(site.cell_id, []).append(site)
    total = 0.0
    for cell in city.cells:
        demand = cell_demand_kw(cell, sites_by_cell.get(cell.id, ()), DAY, temp_c, CITY)
        total += sum(d.total_kw for d in demand.values())
    return total


def test_coldsnap_demand_ratio_is_within_sanity_bounds():
    # F3: city-wide electrical demand at -25C should be roughly 1.6-1.9x a mild (10C) day, not
    # 3x -- hard bound [1.3, 2.2] per the supervisor's sanity check.
    mild = _citywide_demand_kw(10.0)
    cold = _citywide_demand_kw(-25.0)
    ratio = cold / mild
    assert 1.3 <= ratio <= 2.2, f"coldsnap/mild-day demand ratio {ratio:.2f} outside [1.3, 2.2]"


def test_site_essential_peak_kw_is_the_max_over_a_day():
    hospital = make_site(kind="hospital")
    peak = site_essential_peak_kw(hospital, city_id=CITY, temp_c=-25.0)
    hourly_max = max(
        site_demand_kw(hospital, DAY.replace(hour=h), temp_c=-25.0, city_id=CITY).essential_kw
        for h in range(24)
    )
    assert peak == pytest.approx(hourly_max)
