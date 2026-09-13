"""Run-level KPIs built on top of `engine.stepper.ScenarioResult` and `engine.records.TickRecord`
(docs/PLAN.md §6.4-§6.8). Survival hours and unserved kWh per tier are already computed by
`ScenarioResult` (via `engine/kpi.py`'s `RunTotals`) -- the pass-throughs below just give callers a
named entry point into the kpi package without reaching into `ScenarioResult` internals. Every
tariff/VoLL/carbon/shelter-density constant here is a documented demo assumption, not a measurement.
"""

from __future__ import annotations

from collections import defaultdict

from lumen_sim.domain import City, FleetType, Site, Tier
from lumen_sim.engine.clock import TICK_HOURS
from lumen_sim.engine.records import TickRecord
from lumen_sim.engine.stepper import ScenarioResult

# Emergency-shelter floor-area density (m^2/person), matching typical civil-protection guidance for
# gymnasium/school-hall shelter fit-out -- a documented assumption, not a measurement.
SHELTER_M2_PER_PERSON = 3.5

# Illustrative crisis V2G discharge tariff paid to private EV owners (PLAN §6.6); no real number is
# specified in the plan, so this is a demo placeholder for the earnings KPI.
CRISIS_TARIFF_EUR_PER_KWH = 0.30

# Illustrative diesel fuel price for genset burn, used only for the "€ vs diesel baseline" KPI.
DIESEL_PRICE_EUR_PER_KWH = 0.25

# Illustrative grid and diesel-generation carbon intensities for the CO2-avoided pitch estimate --
# not a rigorous lifecycle assessment.
GRID_CARBON_INTENSITY_KG_PER_KWH = 0.50
DIESEL_EMISSION_KG_PER_KWH = 0.70

# Illustrative value-of-lost-load per tier (EUR/kWh unserved), strictly decreasing with tier
# priority so the cost KPI reflects the same priority ordering as the dispatch objective.
VOLL_EUR_PER_KWH_BY_TIER: dict[Tier, float] = {
    Tier.T0D: 50.0,
    Tier.T0: 50.0,
    Tier.T1: 10.0,
    Tier.T2: 3.0,
    Tier.T3: 1.0,
    Tier.T4: 0.2,
}


def survival_hours_by_tier(result: ScenarioResult) -> dict[Tier, float]:
    return result.survival_hours_by_tier


def strict_survival_hours_by_tier(result: ScenarioResult) -> dict[Tier, float]:
    return result.strict_survival_hours_by_tier


def essential_served_kwh_by_tier(result: ScenarioResult) -> dict[Tier, float]:
    return result.essential_served_kwh_by_tier


def essential_shed_kwh_by_tier(result: ScenarioResult) -> dict[Tier, float]:
    return result.essential_shed_kwh_by_tier


def comfort_served_kwh_by_tier(result: ScenarioResult) -> dict[Tier, float]:
    return result.comfort_served_kwh_by_tier


def comfort_shed_kwh_by_tier(result: ScenarioResult) -> dict[Tier, float]:
    return result.comfort_shed_kwh_by_tier


def people_hours_sheltered(
    ticks: list[TickRecord], shelter_sites: list[Site], m2_per_person: float = SHELTER_M2_PER_PERSON
) -> float:
    """Sum of (shelter capacity people) x (hours that shelter's cell/tier row was fully served).

    A shelter is treated as "sheltering" at a tick when its own (cell, tier) row has zero essential
    shed -- there is no per-tick occupancy model yet, so full essential service is the activation
    proxy for "people are safely inside and powered" rather than a measured headcount.
    """
    total = 0.0
    for site in shelter_sites:
        if site.floor_area_m2 is None:
            continue
        capacity_people = site.floor_area_m2 / m2_per_person
        for tick in ticks:
            fully_served = any(
                row.cell_id == site.cell_id and row.tier == site.tier.value and row.essential_shed_kw == 0.0
                for row in tick.cells
            )
            if fully_served:
                total += capacity_people * TICK_HOURS
    return total


def resilience_score_by_district(ticks: list[TickRecord], city: City) -> dict[str, float]:
    """Tier-weighted essential-energy service ratio per district, 0-100.

    score = 100 * sum_tier(weight_tier * served_kwh) / sum_tier(weight_tier * (served_kwh + shed_kwh))
    summed over every cell in the district and every tick given. A district with zero weighted
    demand (no ticks, no cells, or literally nothing ever demanded) scores 100 -- "fully resilient"
    is the right answer for "nothing needed serving", not an undefined division.
    """
    district_by_cell = {cell.id: cell.district_id for cell in city.cells}
    weighted_served: dict[str, float] = defaultdict(float)
    weighted_total: dict[str, float] = defaultdict(float)
    for tick in ticks:
        for row in tick.cells:
            district_id = district_by_cell.get(row.cell_id)
            if district_id is None:
                continue
            weight = Tier(row.tier).weight
            served_kwh = row.essential_served_kw * TICK_HOURS
            shed_kwh = row.essential_shed_kw * TICK_HOURS
            weighted_served[district_id] += weight * served_kwh
            weighted_total[district_id] += weight * (served_kwh + shed_kwh)

    scores: dict[str, float] = {}
    for district in city.districts:
        total = weighted_total.get(district.id, 0.0)
        if total <= 1e-9:
            scores[district.id] = 100.0
            continue
        score = 100.0 * weighted_served.get(district.id, 0.0) / total
        scores[district.id] = max(0.0, min(100.0, score))
    return scores


def ev_owner_earnings_eur(
    result: ScenarioResult, crisis_tariff_eur_per_kwh: float = CRISIS_TARIFF_EUR_PER_KWH
) -> float:
    """Crisis-tariff earnings paid to private EV owners only -- municipal fleets have no owner."""
    return result.ev_discharged_kwh_by_fleet_type.get(FleetType.private, 0.0) * crisis_tariff_eur_per_kwh


def cost_eur(
    result: ScenarioResult,
    fuel_price_eur_per_kwh: float = DIESEL_PRICE_EUR_PER_KWH,
    voll_eur_per_kwh_by_tier: dict[Tier, float] | None = None,
) -> float:
    """Genset fuel cost plus the value of essential and comfort load left unserved."""
    voll = voll_eur_per_kwh_by_tier or VOLL_EUR_PER_KWH_BY_TIER
    fuel_cost = result.genset_fuel_kwh_used * fuel_price_eur_per_kwh
    unserved_cost = sum(
        (result.essential_shed_kwh_by_tier[tier] + result.comfort_shed_kwh_by_tier[tier]) * voll[tier]
        for tier in Tier
    )
    return fuel_cost + unserved_cost


def co2_avoided_kg(
    result: ScenarioResult,
    grid_carbon_intensity_kg_per_kwh: float = GRID_CARBON_INTENSITY_KG_PER_KWH,
    diesel_emission_kg_per_kwh: float = DIESEL_EMISSION_KG_PER_KWH,
) -> float:
    """Illustrative NET CO2 avoided: V2G/battery energy displacing grid draw, net of genset burn.

    A pitch showing only this number can look flattering in diesel-heavy scenarios where the
    displacement credit outweighs the gensets' own emissions. See `diesel_co2_kg` for the gross,
    un-netted diesel-only figure to show alongside it.
    """
    der_discharged_kwh = sum(result.ev_discharged_kwh_by_fleet_type.values()) + result.battery_discharged_kwh
    return (
        der_discharged_kwh * grid_carbon_intensity_kg_per_kwh
        - result.genset_fuel_kwh_used * diesel_emission_kg_per_kwh
    )


def diesel_burned_kwh(result: ScenarioResult) -> float:
    """Plain, honestly-named passthrough onto `genset_fuel_kwh_used` -- a named entry point so
    callers don't have to know the underlying `ScenarioResult` field to report diesel burn."""
    return result.genset_fuel_kwh_used


def diesel_co2_kg(
    result: ScenarioResult, diesel_emission_kg_per_kwh: float = DIESEL_EMISSION_KG_PER_KWH
) -> float:
    """GROSS diesel-only CO2 emissions -- no netting against V2G/battery displacement (unlike
    `co2_avoided_kg`). Report both KPIs together so a pitch can't show only the flattering net
    figure while hiding how much diesel a scenario actually burned.
    """
    return diesel_burned_kwh(result) * diesel_emission_kg_per_kwh
