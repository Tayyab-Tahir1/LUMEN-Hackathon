from datetime import UTC, datetime

import pytest

from lumen_sim.data.loaders import load_city
from lumen_sim.data.synth_loads import (
    ELEC_HEAT_SHARE_BY_CITY,
    ESSENTIAL_FRACTION_BY_KIND,
    FLOOR_AREA_M2_BY_KIND,
    TierDemand,
    cell_demand_kw,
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


def test_elec_heat_share_uses_tallinn_defaults_and_falls_back_for_other_cities():
    assert elec_heat_share("tallinn", "residential") == ELEC_HEAT_SHARE_BY_CITY["tallinn"]["residential"]
    assert elec_heat_share("tallinn", "telecom") == 0.0
    # a city with no configured shares still returns a sane default, not a crash
    assert elec_heat_share("unconfigured-city", "residential") >= 0.0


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
