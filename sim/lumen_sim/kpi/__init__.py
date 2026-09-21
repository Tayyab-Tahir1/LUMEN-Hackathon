"""Run-level KPIs (docs/PLAN.md §6.4-§6.8): survival hours and unserved kWh per tier (pass-through
onto `engine.stepper.ScenarioResult`), people-hours sheltered, resilience score per district,
EV-owner earnings, cost vs a diesel-only baseline, CO2 avoided, and the capacity-gap pitch KPI
(docs/MODEL.md §10a). `compute_kpis` bundles all of it into one JSON-safe dict for the API layer.
"""

from __future__ import annotations

from datetime import datetime

from lumen_sim.domain import Battery, City, EVCluster, Genset, Site
from lumen_sim.engine.records import TickRecord
from lumen_sim.engine.stepper import ScenarioResult
from lumen_sim.kpi.capacity_gap import CapacityGapResult, capacity_gap
from lumen_sim.kpi.metrics import (
    COMFORT_VOLL_FRACTION,
    COMFORT_VOLL_SENSITIVITY_FRACTIONS,
    CRISIS_TARIFF_EUR_PER_KWH,
    DIESEL_EMISSION_KG_PER_KWH,
    DIESEL_PRICE_EUR_PER_KWH,
    GRID_CARBON_INTENSITY_KG_PER_KWH,
    SHELTER_M2_PER_PERSON,
    VOLL_EUR_PER_KWH_BY_TIER,
    co2_avoided_kg,
    co2_intensity_kg_per_mwh_served,
    comfort_served_kwh_by_tier,
    comfort_shed_kwh_by_tier,
    cost_eur,
    diesel_burned_kwh,
    diesel_co2_kg,
    essential_served_kwh_by_tier,
    essential_shed_kwh_by_tier,
    ev_owner_earnings_eur,
    fuel_cost_eur,
    people_hours_sheltered,
    resilience_score_by_district,
    strict_survival_hours_by_tier,
    survival_hours_by_tier,
    unserved_comfort_value_eur,
    unserved_essential_value_eur,
    unserved_value_eur,
)

__all__ = [
    "COMFORT_VOLL_FRACTION",
    "COMFORT_VOLL_SENSITIVITY_FRACTIONS",
    "CRISIS_TARIFF_EUR_PER_KWH",
    "DIESEL_EMISSION_KG_PER_KWH",
    "DIESEL_PRICE_EUR_PER_KWH",
    "GRID_CARBON_INTENSITY_KG_PER_KWH",
    "SHELTER_M2_PER_PERSON",
    "VOLL_EUR_PER_KWH_BY_TIER",
    "CapacityGapResult",
    "capacity_gap",
    "co2_avoided_kg",
    "co2_intensity_kg_per_mwh_served",
    "comfort_served_kwh_by_tier",
    "comfort_shed_kwh_by_tier",
    "compute_kpis",
    "cost_eur",
    "diesel_burned_kwh",
    "diesel_co2_kg",
    "essential_served_kwh_by_tier",
    "essential_shed_kwh_by_tier",
    "ev_owner_earnings_eur",
    "fuel_cost_eur",
    "people_hours_sheltered",
    "resilience_score_by_district",
    "strict_survival_hours_by_tier",
    "survival_hours_by_tier",
    "unserved_comfort_value_eur",
    "unserved_essential_value_eur",
    "unserved_value_eur",
]


def compute_kpis(
    city: City,
    result: ScenarioResult,
    ticks: list[TickRecord],
    ev_clusters: tuple[EVCluster, ...],
    gensets: tuple[Genset, ...],
    batteries: tuple[Battery, ...],
    shelter_sites: list[Site],
    weather_series_c: tuple[float, ...],
    start: datetime,
) -> dict:
    """Every KPI for one run, as one JSON-safe dict: `GET /runs/{id}` and the capacity-gap endpoint
    both build on this. Base fields come from `ScenarioResult.to_dict()` (do not re-derive)."""
    gap = capacity_gap(city, ev_clusters, gensets, batteries, weather_series_c, start)
    payload = result.to_dict()
    payload["people_hours_sheltered"] = people_hours_sheltered(ticks, shelter_sites)
    payload["resilience_score_by_district"] = resilience_score_by_district(ticks, city)
    payload["ev_owner_earnings_eur"] = ev_owner_earnings_eur(result)
    payload["cost_eur"] = cost_eur(result)
    payload["fuel_cost_eur"] = fuel_cost_eur(result)
    payload["unserved_value_eur"] = unserved_value_eur(result)
    payload["unserved_essential_value_eur"] = unserved_essential_value_eur(result)
    payload["unserved_comfort_value_eur"] = unserved_comfort_value_eur(result)
    payload["unserved_comfort_value_eur_sensitivity"] = {
        str(fraction): unserved_comfort_value_eur(result, comfort_fraction=fraction)
        for fraction in COMFORT_VOLL_SENSITIVITY_FRACTIONS
    }
    payload["co2_avoided_kg"] = co2_avoided_kg(result)
    payload["diesel_burned_kwh"] = diesel_burned_kwh(result)
    payload["diesel_co2_kg"] = diesel_co2_kg(result)
    payload["co2_intensity_kg_per_mwh_served"] = co2_intensity_kg_per_mwh_served(result)
    payload["capacity_gap"] = {
        "worst_hour": gap.worst_hour,
        "demand_kw": gap.demand_kw,
        "gensets_kw": gap.gensets_kw,
        "v2g_kw": gap.v2g_kw,
        "backup_packs_kw": gap.backup_packs_kw,
        "gap_kw": gap.gap_kw,
    }
    return payload
