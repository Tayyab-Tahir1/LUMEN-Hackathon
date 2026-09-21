"""Run-level KPIs built on top of `engine.stepper.ScenarioResult` and `engine.records.TickRecord`
(docs/PLAN.md §6.4-§6.8). Survival hours and unserved kWh per tier are already computed by
`ScenarioResult` (via `engine/kpi.py`'s `RunTotals`) -- the pass-throughs below just give callers a
named entry point into the kpi package without reaching into `ScenarioResult` internals. Every
tariff/VoLL/carbon/shelter-density constant here is a documented demo assumption, not a measurement.
"""

from __future__ import annotations

from collections import defaultdict

from lumen_sim.data.synth_loads import estimate_floor_area_m2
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

# S8 bug fix (Opus review HIGH #4, Lumen supervisor fable decision): unserved COMFORT load used to
# be priced at the same full per-tier VoLL as unserved ESSENTIAL load in `unserved_value_eur`,
# which is what made `valencia_blackout` look like a net loss for Lumen -- Lumen trades a little
# comfort-tier shedding for materially better essential-tier survival, a real, intentional dispatch
# choice the old combined KPI priced as if comfort mattered as much as essential.
#
# This constant is a SEPARATE, independently-chosen KPI-reporting assumption -- deliberately NOT
# `optim.problem.COMFORT_EPSILON` (the MILP's own internal objective weight for comfort vs
# essential). Reusing the optimiser's own weight to price its own output would be circular: it
# would score the MILP against the exact preference it was told to optimise for, rather than an
# independent judgment of what comfort-tier load is actually worth. 0.10 (10% of the same tier's
# essential VoLL) is a demo placeholder, not a measurement -- see `COMFORT_VOLL_SENSITIVITY_FRACTIONS`
# for the sensitivity range reported alongside the default.
COMFORT_VOLL_FRACTION = 0.10
COMFORT_VOLL_SENSITIVITY_FRACTIONS: tuple[float, ...] = (0.05, 0.10, 0.25)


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
    """Sum of (shelter capacity people) x (hours that shelter was activated *and* its own (cell,
    tier) row had zero essential shed) -- there is no per-tick occupancy model yet, so full
    essential service while activated is the proxy for "people are safely inside and powered"
    rather than a measured headcount.

    Bug fix (S8, supervisor report): this previously always returned 0.0, for two compounding
    reasons. (1) It gated on `Site.floor_area_m2` being set directly on the site, which the OSM
    pipeline never populates (always `None` -- floor area is only ever *estimated* on demand via
    `data.synth_loads.estimate_floor_area_m2`, the same helper `synth_loads.site_demand_kw` uses
    for this site's own demand). (2) Even with that fixed, it never checked
    `TickRecord.activated_shelter_ids`: a shelter that is never activated has zero demand, hence
    trivially "zero shed" -- and a cell/tier row aggregates *every* site of that tier in the cell,
    not just this shelter, so "row fully served" alone does not mean this shelter's occupants are
    actually inside and powered. Both are required now.
    """
    total = 0.0
    for site in shelter_sites:
        capacity_people = estimate_floor_area_m2(site) / m2_per_person
        for tick in ticks:
            if site.id not in tick.activated_shelter_ids:
                continue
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


def fuel_cost_eur(result: ScenarioResult, fuel_price_eur_per_kwh: float = DIESEL_PRICE_EUR_PER_KWH) -> float:
    """Genset diesel fuel cost alone (illustrative price, `DIESEL_PRICE_EUR_PER_KWH`) -- split out
    of `cost_eur` (S8 bug report) so a caller can report fuel spend separately from the much
    larger value-of-lost-load term instead of only their sum."""
    return result.genset_fuel_kwh_used * fuel_price_eur_per_kwh


def unserved_essential_value_eur(
    result: ScenarioResult, voll_eur_per_kwh_by_tier: dict[Tier, float] | None = None
) -> float:
    """Value-of-lost-load for ESSENTIAL load alone, at the full illustrative per-tier VoLL
    (`VOLL_EUR_PER_KWH_BY_TIER`) -- the headline unserved-value figure (S8, Opus review HIGH #4):
    essential shedding is the dispatch failure a VoLL table is meant to price. See
    `unserved_comfort_value_eur` for the separately-priced comfort term."""
    voll = voll_eur_per_kwh_by_tier or VOLL_EUR_PER_KWH_BY_TIER
    return sum(result.essential_shed_kwh_by_tier[tier] * voll[tier] for tier in Tier)


def unserved_comfort_value_eur(
    result: ScenarioResult,
    voll_eur_per_kwh_by_tier: dict[Tier, float] | None = None,
    comfort_fraction: float = COMFORT_VOLL_FRACTION,
) -> float:
    """Value-of-lost-load for COMFORT load alone, at `comfort_fraction` (default
    `COMFORT_VOLL_FRACTION`) of the same tier's full VoLL -- split out of the old combined
    `unserved_value_eur` (S8, Opus review HIGH #4) because pricing comfort shedding at the same
    full VoLL as essential shedding made a deliberate, minor comfort-for-essential dispatch
    trade-off (see `valencia_blackout`) look like a net loss. Pass `comfort_fraction` explicitly to
    compute the sensitivity range (`COMFORT_VOLL_SENSITIVITY_FRACTIONS`)."""
    voll = voll_eur_per_kwh_by_tier or VOLL_EUR_PER_KWH_BY_TIER
    return sum(
        result.comfort_shed_kwh_by_tier[tier] * voll[tier] * comfort_fraction for tier in Tier
    )


def unserved_value_eur(
    result: ScenarioResult, voll_eur_per_kwh_by_tier: dict[Tier, float] | None = None
) -> float:
    """Combined value-of-lost-load: essential at full VoLL plus comfort at the default
    `COMFORT_VOLL_FRACTION` -- kept as one figure for `GET /runs/{id}`'s `kpis.cost_eur`; see
    `unserved_essential_value_eur`/`unserved_comfort_value_eur` for the two terms individually and
    priced independently (S8, Opus review HIGH #4)."""
    return unserved_essential_value_eur(
        result, voll_eur_per_kwh_by_tier
    ) + unserved_comfort_value_eur(result, voll_eur_per_kwh_by_tier)


def cost_eur(
    result: ScenarioResult,
    fuel_price_eur_per_kwh: float = DIESEL_PRICE_EUR_PER_KWH,
    voll_eur_per_kwh_by_tier: dict[Tier, float] | None = None,
) -> float:
    """Genset fuel cost plus the value of essential (full VoLL) and comfort (VoLL x
    `COMFORT_VOLL_FRACTION`) load left unserved -- kept as the single combined figure `GET
    /runs/{id}`'s `kpis.cost_eur` already exposes; see `fuel_cost_eur`/`unserved_essential_value_eur`/
    `unserved_comfort_value_eur` for the terms individually."""
    return (
        fuel_cost_eur(result, fuel_price_eur_per_kwh)
        + unserved_value_eur(result, voll_eur_per_kwh_by_tier)
    )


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


def co2_intensity_kg_per_mwh_served(
    result: ScenarioResult, diesel_emission_kg_per_kwh: float = DIESEL_EMISSION_KG_PER_KWH
) -> float:
    """Gross diesel CO2 per MWh of essential load actually served (S8 bug report): a controller
    that dispatches gensets harder to keep *more* essential load alive can legitimately show a
    higher absolute `diesel_co2_kg` than one that sheds more load and burns less fuel -- comparing
    the two arms' absolute CO2 alone can read as "Lumen is worse" when it served substantially
    more load. Dividing by served essential energy makes the comparison load-adjusted. `0.0` when
    no essential load was served at all (nothing to divide by, not an undefined ratio)."""
    served_mwh = sum(result.essential_served_kwh_by_tier.values()) / 1000.0
    if served_mwh <= 1e-9:
        return 0.0
    return diesel_co2_kg(result, diesel_emission_kg_per_kwh) / served_mwh
