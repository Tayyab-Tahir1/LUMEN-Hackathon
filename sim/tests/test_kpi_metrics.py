"""Hand-computed KPI checks on a tiny 2-tick toy run (S4 brief, deliverable 2)."""

from __future__ import annotations

from dataclasses import fields
from datetime import datetime

import pytest

from lumen_sim.domain import Battery, Cell, City, District, EVCluster, FleetType, Genset, Site, Tier
from lumen_sim.engine.records import CellTierRecord, TickRecord
from lumen_sim.engine.stepper import ScenarioResult
from lumen_sim.kpi.capacity_gap import capacity_gap
from lumen_sim.kpi.metrics import (
    COMFORT_VOLL_FRACTION,
    CRISIS_TARIFF_EUR_PER_KWH,
    DIESEL_EMISSION_KG_PER_KWH,
    DIESEL_PRICE_EUR_PER_KWH,
    GRID_CARBON_INTENSITY_KG_PER_KWH,
    SHELTER_M2_PER_PERSON,
    VOLL_EUR_PER_KWH_BY_TIER,
    co2_avoided_kg,
    co2_intensity_kg_per_mwh_served,
    cost_eur,
    essential_shed_kwh_by_tier,
    ev_owner_earnings_eur,
    fuel_cost_eur,
    people_hours_sheltered,
    resilience_score_by_district,
    survival_hours_by_tier,
    unserved_comfort_value_eur,
    unserved_essential_value_eur,
    unserved_value_eur,
)

START = datetime(2026, 1, 15, 0, 0)
TICK_HOURS = 0.25


def _zero_tier_row(cell_id: str, tier: Tier) -> CellTierRecord:
    return CellTierRecord(
        cell_id=cell_id, tier=tier.value, essential_served_kw=0.0, essential_shed_kw=0.0,
        comfort_served_kw=0.0, comfort_shed_kw=0.0,
    )


def _tick(
    tick: int, rows: list[CellTierRecord], activated_shelter_ids: list[str] | None = None
) -> TickRecord:
    all_tiers_c1 = {r.tier for r in rows if r.cell_id == "c1"}
    all_tiers_c2 = {r.tier for r in rows if r.cell_id == "c2"}
    filled = list(rows)
    for cell_id, present in (("c1", all_tiers_c1), ("c2", all_tiers_c2)):
        for tier in Tier:
            if tier.value not in present:
                filled.append(_zero_tier_row(cell_id, tier))
    return TickRecord(
        tick=tick, timestamp=START, temperature_c=-25.0, energised_cell_ids=["c1", "c2"],
        forced_off_cell_ids=[], tier_exempt=False, damaged_edges=[], islands=[], cells=filled,
        der=[], planned_vs_applied=[], charger_commands=[], alerts=[], import_cap_shed_kw=0.0,
        activated_shelter_ids=activated_shelter_ids or [],
    )


@pytest.fixture
def toy_ticks() -> list[TickRecord]:
    tick0 = _tick(0, [
        CellTierRecord(cell_id="c1", tier="T0", essential_served_kw=40.0, essential_shed_kw=0.0,
                       comfort_served_kw=0.0, comfort_shed_kw=0.0),
        CellTierRecord(cell_id="c1", tier="T1", essential_served_kw=10.0, essential_shed_kw=0.0,
                       comfort_served_kw=0.0, comfort_shed_kw=0.0),
        CellTierRecord(cell_id="c2", tier="T2", essential_served_kw=0.0, essential_shed_kw=20.0,
                       comfort_served_kw=0.0, comfort_shed_kw=0.0),
    ], activated_shelter_ids=["shelter-1"])
    tick1 = _tick(1, [
        CellTierRecord(cell_id="c1", tier="T0", essential_served_kw=40.0, essential_shed_kw=0.0,
                       comfort_served_kw=0.0, comfort_shed_kw=0.0),
        CellTierRecord(cell_id="c1", tier="T1", essential_served_kw=0.0, essential_shed_kw=10.0,
                       comfort_served_kw=0.0, comfort_shed_kw=0.0),
        CellTierRecord(cell_id="c2", tier="T2", essential_served_kw=0.0, essential_shed_kw=20.0,
                       comfort_served_kw=0.0, comfort_shed_kw=0.0),
    ])
    return [tick0, tick1]


@pytest.fixture
def toy_city() -> City:
    d1 = District(id="d1", name="D1", cell_ids=("c1",))
    d2 = District(id="d2", name="D2", cell_ids=("c2",))
    c1 = Cell(id="c1", district_id="d1", group_id="1.1", polygon={}, centroid_lat=59.4,
              centroid_lon=24.7, population_estimate=1000, breaker_closed=True, energised=True)
    c2 = Cell(id="c2", district_id="d2", group_id="1.2", polygon={}, centroid_lat=59.5,
              centroid_lon=24.8, population_estimate=1000, breaker_closed=True, energised=True)
    shelter = Site(id="shelter-1", name="Shelter 1", tier=Tier.T1, kind="school", lat=59.4, lon=24.7,
                    cell_id="c1", floor_area_m2=350.0)
    return City(id="toy", name="Toy", bbox=(0, 0, 1, 1), districts=(d1, d2), cells=(c1, c2),
                sites=(shelter,), edges=())


def _toy_result() -> ScenarioResult:
    zero_tier = dict.fromkeys(Tier, 0.0)
    essential_shed = {**zero_tier, Tier.T1: 2.5, Tier.T2: 10.0}
    return ScenarioResult(
        essential_served_kwh_by_tier=dict(zero_tier), essential_shed_kwh_by_tier=essential_shed,
        comfort_served_kwh_by_tier=dict(zero_tier), comfort_shed_kwh_by_tier=dict(zero_tier),
        survival_hours_by_tier={**zero_tier, Tier.T0: 72.0}, max_island_cell_count=1,
        ticks_with_active_pooling=0,
        ev_discharged_kwh_by_fleet_type={
            FleetType.private: 100.0, FleetType.bus: 20.0, FleetType.van: 0.0, FleetType.taxi: 0.0,
        },
        battery_discharged_kwh=5.0, genset_fuel_kwh_used=50.0,
        strict_survival_hours_by_tier={**zero_tier, Tier.T0: 70.0},
        import_cap_shed_kwh=0.0, ticks_import_cap_enforced=0,
    )


def test_survival_hours_and_unserved_kwh_are_pass_through_not_recomputed():
    result = _toy_result()
    assert survival_hours_by_tier(result) is result.survival_hours_by_tier
    assert essential_shed_kwh_by_tier(result) is result.essential_shed_kwh_by_tier


def test_people_hours_sheltered_counts_only_activated_and_fully_served_ticks(toy_ticks, toy_city):
    shelters = [s for s in toy_city.sites if s.kind == "school"]
    hours = people_hours_sheltered(toy_ticks, shelters)
    capacity_people = 350.0 / SHELTER_M2_PER_PERSON
    # tick 0: activated and fully served (counts). tick 1: not fully served (never counted).
    assert hours == pytest.approx(capacity_people * TICK_HOURS)


def test_people_hours_sheltered_is_zero_if_never_activated_even_when_fully_served(toy_city):
    # Bug fix regression (S8): a shelter with zero demand (never activated) trivially reads
    # "zero essential shed" on its own row -- that alone must NOT count as "sheltering".
    fully_served_but_never_activated = [
        _tick(0, [
            CellTierRecord(cell_id="c1", tier="T1", essential_served_kw=0.0, essential_shed_kw=0.0,
                           comfort_served_kw=0.0, comfort_shed_kw=0.0),
        ], activated_shelter_ids=[]),
    ]
    shelters = [s for s in toy_city.sites if s.kind == "school"]
    assert people_hours_sheltered(fully_served_but_never_activated, shelters) == 0.0


def test_people_hours_sheltered_falls_back_to_estimated_floor_area_when_unset():
    # Bug fix regression (S8): the real OSM pipeline never sets `Site.floor_area_m2` directly --
    # it must fall back to `data.synth_loads.estimate_floor_area_m2`'s kind-based table, not skip
    # the site outright.
    shelter_no_area = Site(
        id="shelter-2", name="Shelter 2", tier=Tier.T1, kind="shelter", lat=59.4, lon=24.7,
        cell_id="c1", floor_area_m2=None,
    )
    ticks = [
        _tick(0, [
            CellTierRecord(cell_id="c1", tier="T1", essential_served_kw=5.0, essential_shed_kw=0.0,
                           comfort_served_kw=0.0, comfort_shed_kw=0.0),
        ], activated_shelter_ids=["shelter-2"]),
    ]
    hours = people_hours_sheltered(ticks, [shelter_no_area])
    assert hours > 0.0  # would be 0.0 pre-fix, since floor_area_m2 is None


def test_resilience_score_by_district_hand_computed(toy_ticks, toy_city):
    scores = resilience_score_by_district(toy_ticks, toy_city)
    assert scores["d1"] == pytest.approx(100 * 20250 / 20500, rel=1e-9)
    assert scores["d2"] == pytest.approx(0.0)
    for score in scores.values():
        assert 0.0 <= score <= 100.0


def test_resilience_score_is_100_for_a_district_with_zero_demand():
    empty_district = District(id="d3", name="D3", cell_ids=("c3",))
    c3 = Cell(id="c3", district_id="d3", group_id="1.3", polygon={}, centroid_lat=59.4,
              centroid_lon=24.7, population_estimate=0, breaker_closed=True, energised=True)
    city = City(id="toy2", name="Toy2", bbox=(0, 0, 1, 1), districts=(empty_district,), cells=(c3,),
                sites=(), edges=())
    scores = resilience_score_by_district([_tick(0, [])], city)
    assert scores["d3"] == 100.0


def test_resilience_score_bounds_across_random_combinations():
    import random

    rng = random.Random(7)
    d1 = District(id="d1", name="D1", cell_ids=("c1",))
    c1 = Cell(id="c1", district_id="d1", group_id="1.1", polygon={}, centroid_lat=59.4,
              centroid_lon=24.7, population_estimate=100, breaker_closed=True, energised=True)
    city = City(id="toy3", name="Toy3", bbox=(0, 0, 1, 1), districts=(d1,), cells=(c1,), sites=(),
                edges=())
    for _ in range(20):
        rows = [
            CellTierRecord(
                cell_id="c1", tier=tier.value, essential_served_kw=rng.uniform(0, 100),
                essential_shed_kw=rng.uniform(0, 100), comfort_served_kw=0.0, comfort_shed_kw=0.0,
            )
            for tier in Tier
        ]
        scores = resilience_score_by_district([_tick(0, rows)], city)
        assert 0.0 <= scores["d1"] <= 100.0


def test_ev_owner_earnings_pays_only_private_fleet():
    result = _toy_result()
    earnings = ev_owner_earnings_eur(result)
    assert earnings == pytest.approx(100.0 * CRISIS_TARIFF_EUR_PER_KWH)


def test_cost_eur_is_fuel_plus_voll_of_unserved_energy():
    result = _toy_result()
    expected = 50.0 * DIESEL_PRICE_EUR_PER_KWH + (
        2.5 * VOLL_EUR_PER_KWH_BY_TIER[Tier.T1] + 10.0 * VOLL_EUR_PER_KWH_BY_TIER[Tier.T2]
    )
    assert cost_eur(result) == pytest.approx(expected)


def test_cost_eur_is_exactly_fuel_cost_eur_plus_unserved_value_eur():
    # S8 bug report: cost_eur must stay the sum of its two now-separately-exposed terms.
    result = _toy_result()
    assert cost_eur(result) == pytest.approx(fuel_cost_eur(result) + unserved_value_eur(result))


def test_fuel_cost_eur_is_genset_fuel_alone():
    result = _toy_result()
    assert fuel_cost_eur(result) == pytest.approx(50.0 * DIESEL_PRICE_EUR_PER_KWH)


def test_unserved_value_eur_is_voll_weighted_shed_alone():
    result = _toy_result()
    expected = 2.5 * VOLL_EUR_PER_KWH_BY_TIER[Tier.T1] + 10.0 * VOLL_EUR_PER_KWH_BY_TIER[Tier.T2]
    assert unserved_value_eur(result) == pytest.approx(expected)


def _toy_result_with_comfort_shed() -> ScenarioResult:
    # S8 bug fix regression (Opus review HIGH #4): a toy case with BOTH essential and comfort
    # shedding, so the essential/comfort VoLL split is pinned against real, non-zero comfort data
    # rather than only against `_toy_result`'s all-zero comfort_shed_kwh_by_tier.
    zero_tier = dict.fromkeys(Tier, 0.0)
    essential_shed = {**zero_tier, Tier.T1: 2.5}
    comfort_shed = {**zero_tier, Tier.T1: 8.0}
    return ScenarioResult(
        essential_served_kwh_by_tier=dict(zero_tier), essential_shed_kwh_by_tier=essential_shed,
        comfort_served_kwh_by_tier=dict(zero_tier), comfort_shed_kwh_by_tier=comfort_shed,
        survival_hours_by_tier=dict(zero_tier), max_island_cell_count=0, ticks_with_active_pooling=0,
        ev_discharged_kwh_by_fleet_type=dict.fromkeys(FleetType, 0.0),
        battery_discharged_kwh=0.0, genset_fuel_kwh_used=0.0,
        strict_survival_hours_by_tier=dict(zero_tier), import_cap_shed_kwh=0.0,
        ticks_import_cap_enforced=0,
    )


def test_unserved_essential_value_eur_ignores_comfort_shed():
    # S8 bug fix (Opus review HIGH #4): essential and comfort must be priced independently -- the
    # essential-only figure must not be inflated by comfort-tier shedding.
    result = _toy_result_with_comfort_shed()
    assert unserved_essential_value_eur(result) == pytest.approx(2.5 * VOLL_EUR_PER_KWH_BY_TIER[Tier.T1])


def test_unserved_comfort_value_eur_uses_the_documented_fraction_by_default():
    result = _toy_result_with_comfort_shed()
    expected = 8.0 * VOLL_EUR_PER_KWH_BY_TIER[Tier.T1] * COMFORT_VOLL_FRACTION
    assert unserved_comfort_value_eur(result) == pytest.approx(expected)


def test_unserved_comfort_value_eur_accepts_an_explicit_sensitivity_fraction():
    result = _toy_result_with_comfort_shed()
    for fraction in (0.05, 0.25):
        expected = 8.0 * VOLL_EUR_PER_KWH_BY_TIER[Tier.T1] * fraction
        assert unserved_comfort_value_eur(result, comfort_fraction=fraction) == pytest.approx(expected)


def test_unserved_value_eur_is_exactly_essential_plus_default_comfort():
    # S8 bug fix (Opus review HIGH #4): the combined figure must stay the sum of the two
    # independently-priced terms, not a single full-VoLL weighting of essential + comfort together.
    result = _toy_result_with_comfort_shed()
    assert unserved_value_eur(result) == pytest.approx(
        unserved_essential_value_eur(result) + unserved_comfort_value_eur(result)
    )


def test_co2_intensity_kg_per_mwh_served_is_gross_co2_divided_by_served_mwh():
    result = _toy_result()
    result.essential_served_kwh_by_tier[Tier.T0] = 2_000.0  # 2 MWh served
    expected_co2_kg = 50.0 * DIESEL_EMISSION_KG_PER_KWH
    assert co2_intensity_kg_per_mwh_served(result) == pytest.approx(expected_co2_kg / 2.0)


def test_co2_intensity_kg_per_mwh_served_is_zero_when_nothing_served():
    result = _toy_result()  # every essential_served_kwh_by_tier entry is 0.0
    assert co2_intensity_kg_per_mwh_served(result) == 0.0


def test_co2_avoided_nets_genset_burn_against_der_displacement():
    result = _toy_result()
    expected = 125.0 * GRID_CARBON_INTENSITY_KG_PER_KWH - 50.0 * DIESEL_EMISSION_KG_PER_KWH
    assert co2_avoided_kg(result) == pytest.approx(expected)


def test_voll_decreases_with_tier_priority():
    values = [VOLL_EUR_PER_KWH_BY_TIER[t] for t in Tier]
    assert values == sorted(values, reverse=True)


def test_scenario_result_has_expected_fields():
    # guards against the toy fixture drifting from the real ScenarioResult shape
    names = {f.name for f in fields(ScenarioResult)}
    assert "essential_shed_kwh_by_tier" in names
    assert "ev_discharged_kwh_by_fleet_type" in names


# --- capacity gap ---


def _capacity_city() -> City:
    d1 = District(id="d1", name="D1", cell_ids=("c1",))
    c1 = Cell(id="c1", district_id="d1", group_id="1.1", polygon={}, centroid_lat=59.4,
              centroid_lon=24.7, population_estimate=0, breaker_closed=True, energised=True)
    siren = Site(id="siren-1", name="Siren", tier=Tier.T0, kind="siren_synthetic", lat=59.4, lon=24.7,
                 cell_id="c1")
    return City(id="cap", name="Cap", bbox=(0, 0, 1, 1), districts=(d1,), cells=(c1,), sites=(siren,),
                edges=())


def test_capacity_gap_finds_the_worst_hour_and_reports_a_surplus():
    city = _capacity_city()
    genset = Genset(id="g1", cell_id="c1", kw=10.0, fuel_hours=100.0, min_load_frac=0.1)
    battery = Battery(id="b1", cell_id="c1", capacity_kwh=10.0, p_charge_kw=2.0, p_discharge_kw=2.0,
                      soc=1.0)
    ev = EVCluster(
        id="ev1", cell_id="c1", fleet_type=FleetType.private, n_vehicles=5, capacity_kwh_total=100.0,
        p_charge_kw_total=20.0, p_discharge_kw_total=20.0, v2g_share=1.0, soc_mean=1.0,
        reserve_soc_mean=0.0,
        availability_by_hour=tuple(0.2 if h == 0 else 0.9 if h == 1 else 0.0 for h in range(24)),
    )
    weather = tuple([20.0] * 4 + [-25.0] * 4)
    result = capacity_gap(city, (ev,), (genset,), (battery,), weather, START)
    assert result.worst_hour == 0
    assert result.demand_kw == pytest.approx(0.5)
    assert result.gensets_kw == pytest.approx(10.0)
    assert result.backup_packs_kw == pytest.approx(2.0)
    assert result.v2g_kw == pytest.approx(4.0)
    assert result.gap_kw == pytest.approx(0.5 - 16.0)
    assert result.gap_kw < 0  # DER exceeds demand at every hour: a surplus


def test_capacity_gap_reports_a_shortage_when_der_is_thin():
    city = _capacity_city()
    genset = Genset(id="g1", cell_id="c1", kw=0.05, fuel_hours=100.0, min_load_frac=0.1)
    ev = EVCluster(
        id="ev1", cell_id="c1", fleet_type=FleetType.private, n_vehicles=1, capacity_kwh_total=5.0,
        p_charge_kw_total=0.05, p_discharge_kw_total=0.05, v2g_share=1.0, soc_mean=1.0,
        reserve_soc_mean=0.0, availability_by_hour=(0.1,) * 24,
    )
    weather = (20.0,) * 4
    result = capacity_gap(city, (ev,), (genset,), (), weather, START)
    assert result.gap_kw > 0  # demand (0.5 kW) exceeds the thin DER: a shortage
