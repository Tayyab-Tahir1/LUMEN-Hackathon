"""M5: honestly-named diesel KPIs -- `diesel_burned_kwh` (passthrough) and `diesel_co2_kg` (gross,
un-netted diesel-only emissions), distinct from `co2_avoided_kg`'s net figure."""

from __future__ import annotations

from dataclasses import dataclass, field

from lumen_sim.domain import FleetType, Tier
from lumen_sim.kpi.metrics import (
    DIESEL_EMISSION_KG_PER_KWH,
    co2_avoided_kg,
    diesel_burned_kwh,
    diesel_co2_kg,
)


@dataclass
class _FakeResult:
    genset_fuel_kwh_used: float = 100.0
    ev_discharged_kwh_by_fleet_type: dict = field(default_factory=lambda: {FleetType.private: 20.0})
    battery_discharged_kwh: float = 5.0
    essential_shed_kwh_by_tier: dict = field(default_factory=lambda: dict.fromkeys(Tier, 0.0))
    comfort_shed_kwh_by_tier: dict = field(default_factory=lambda: dict.fromkeys(Tier, 0.0))


def test_diesel_burned_kwh_is_a_plain_passthrough():
    result = _FakeResult(genset_fuel_kwh_used=123.4)
    assert diesel_burned_kwh(result) == 123.4


def test_diesel_co2_kg_is_gross_no_netting():
    result = _FakeResult(genset_fuel_kwh_used=100.0)
    assert diesel_co2_kg(result) == 100.0 * DIESEL_EMISSION_KG_PER_KWH


def test_diesel_co2_kg_respects_custom_emission_factor():
    result = _FakeResult(genset_fuel_kwh_used=50.0)
    assert diesel_co2_kg(result, diesel_emission_kg_per_kwh=1.0) == 50.0


def test_diesel_co2_kg_and_co2_avoided_kg_diverge_when_diesel_dominates():
    """The whole point of M5: co2_avoided_kg nets diesel burn against DER displacement and can go
    negative or look flattering, while diesel_co2_kg never nets anything -- it is strictly the
    diesel-only gross figure. They must not be the same computation."""
    result = _FakeResult(
        genset_fuel_kwh_used=1000.0,
        ev_discharged_kwh_by_fleet_type={FleetType.private: 1.0},
        battery_discharged_kwh=0.0,
    )
    net = co2_avoided_kg(result)
    gross = diesel_co2_kg(result)
    assert gross == 1000.0 * DIESEL_EMISSION_KG_PER_KWH
    assert net < gross  # net has DER displacement credited against it; gross does not
