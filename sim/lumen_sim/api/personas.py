"""Synthetic consumer personas for the PWA (docs/PLAN.md §6.7): everyday consumption/price, EV
session, PV production and export earnings, CO2 avoided, outage group and share ring.

Grounded in real data where it exists (the committed Tallinn twin's cells/groups, the Elering spot
price snapshot, the Open-Meteo irradiance snapshot) and clearly-documented synthetic shapes where
no real per-household data exists (there is no real smart-meter feed in this project) -- the 24h
consumption/PV curves are illustrative demo shapes, not measurements.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from lumen_sim.data import elering, weather
from lumen_sim.data.loaders import load_city
from lumen_sim.domain import City, FleetType
from lumen_sim.kpi.metrics import GRID_CARBON_INTENSITY_KG_PER_KWH
from lumen_sim.scenarios.assets import augment_with_synthetic_assets

# Stylized residential daily load shape (fraction of daily kWh per hour, 0-23h), a typical
# double-peak (morning + evening) household curve -- illustrative, not measured.
_LOAD_SHAPE = (
    0.02, 0.02, 0.02, 0.02, 0.02, 0.03, 0.05, 0.06, 0.05, 0.04, 0.04, 0.04,
    0.04, 0.04, 0.04, 0.04, 0.05, 0.07, 0.08, 0.07, 0.05, 0.04, 0.03, 0.02,
)
# Day/night NPS price multiplier applied to the single live spot-price reading to build an
# illustrative 24h curve (real day-ahead prices are hourly; the live snapshot carries only "now").
_PRICE_SHAPE = (
    0.75, 0.70, 0.68, 0.68, 0.72, 0.85, 1.05, 1.15, 1.05, 0.95, 0.90, 0.90,
    0.90, 0.90, 0.95, 1.00, 1.10, 1.25, 1.30, 1.15, 1.00, 0.90, 0.82, 0.78,
)
PEAK_HOURS = frozenset(range(7, 23))  # 07:00-22:59 ToU peak window, matching Estonian retail practice
EXPORT_TARIFF_EUR_PER_KWH = 0.08  # illustrative feed-in tariff for everyday (non-crisis) PV export
PV_SYSTEM_KWP = 6.0  # illustrative residential rooftop size
STANDARD_IRRADIANCE_W_PER_M2 = 1000.0  # STC reference irradiance for the simple PV model below


@dataclass(frozen=True)
class Persona:
    id: str
    label: str
    daily_kwh: float
    has_ev: bool
    has_pv: bool


PERSONAS: dict[str, Persona] = {
    "family_kesklinn": Persona("family_kesklinn", "Family, Kesklinn apartment", 12.0, False, False),
    "ev_owner_lasnamae": Persona("ev_owner_lasnamae", "EV owner, Lasnamäe", 18.0, True, False),
    "prosumer_pirita": Persona("prosumer_pirita", "Prosumer with rooftop PV, Pirita", 14.0, False, True),
}


def _city() -> City:
    return augment_with_synthetic_assets(load_city("tallinn"))


def _stable_index(key: str, modulus: int) -> int:
    """Deterministic, process-independent index for `key` in `[0, modulus)`.

    Python's builtin `hash()` is salted per-process (`PYTHONHASHSEED` randomization by default), so
    the same persona would map to a different cell every time the API process restarts. `sha256` has
    no such salt: the same string always digests to the same bytes, in this process or any other.
    """
    digest = hashlib.sha256(key.encode()).digest()
    return int.from_bytes(digest[:8], "big") % modulus


def _persona_cell(city: City, persona: Persona):
    # Deterministic assignment: hash the persona id into the sorted cell list. There is no real
    # household->cell registry in this project (synthetic personas, not real customers).
    cells = sorted(city.cells, key=lambda c: c.id)
    return cells[_stable_index(persona.id, len(cells))]


def _share_ring(city: City, group_id: str, exclude_cell_id: str, limit: int = 5) -> list[str]:
    return [c.id for c in sorted(city.cells, key=lambda c: c.id)
            if c.group_id == group_id and c.id != exclude_cell_id][:limit]


def build_persona(persona_id: str) -> dict:
    if persona_id not in PERSONAS:
        raise KeyError(f"unknown persona {persona_id!r}; see PERSONAS")
    persona = PERSONAS[persona_id]
    city = _city()
    cell = _persona_cell(city, persona)

    consumption_kwh_by_hour = [persona.daily_kwh * frac for frac in _LOAD_SHAPE]
    spot_price = elering.fetch(live=False).nps_price_eur_per_mwh or 80.0
    price_eur_per_mwh_by_hour = [spot_price * mult for mult in _PRICE_SHAPE]

    hourly = list(enumerate(zip(consumption_kwh_by_hour, price_eur_per_mwh_by_hour, strict=True)))
    off_peak_cost = sum(kwh * price / 1000.0 for hour, (kwh, price) in hourly if hour not in PEAK_HOURS)
    peak_cost = sum(kwh * price / 1000.0 for hour, (kwh, price) in hourly if hour in PEAK_HOURS)

    ev_session = None
    if persona.has_ev:
        # There is no per-persona vehicle registry; approximate one vehicle's overnight session
        # from typical private-EV parameters used city-wide (`data/synth_fleet.py`'s private cluster
        # assumptions), rather than a real per-customer charging record.
        ev_session = {
            "kwh": 22.0, "cost_eur": 22.0 * (spot_price * _PRICE_SHAPE[2]) / 1000.0,
            "smart_charging_savings_eur": round(22.0 * spot_price * (1 - min(_PRICE_SHAPE)) / 1000.0, 2),
            "soc_pct": 82.0, "next_departure": "07:30", "fleet_type": FleetType.private.value,
        }

    pv_production_kwh_by_hour = None
    export_earnings_eur = 0.0
    co2_avoided_kg = 0.0
    if persona.has_pv:
        grid = weather.fetch(city, live=False).points[0]  # nearest-available grid point (illustrative)
        pv_production_kwh_by_hour = [
            PV_SYSTEM_KWP * max(0.0, irradiance) / STANDARD_IRRADIANCE_W_PER_M2
            for irradiance in grid.shortwave_radiation[:24]
        ]
        exported_kwh = max(0.0, sum(pv_production_kwh_by_hour) - persona.daily_kwh * 0.4)
        export_earnings_eur = exported_kwh * EXPORT_TARIFF_EUR_PER_KWH
        co2_avoided_kg = exported_kwh * GRID_CARBON_INTENSITY_KG_PER_KWH

    return {
        "persona": persona.id,
        "cell_id": cell.id,
        "district_id": cell.district_id,
        "outage_group": cell.group_id,
        "share_ring": _share_ring(city, cell.group_id, cell.id),
        "consumption_kwh_by_hour": consumption_kwh_by_hour,
        "price_eur_per_mwh_by_hour": price_eur_per_mwh_by_hour,
        "off_peak_cost_eur": round(off_peak_cost, 4),
        "peak_cost_eur": round(peak_cost, 4),
        "ev_session": ev_session,
        "pv_production_kwh_by_hour": pv_production_kwh_by_hour,
        "export_earnings_eur": round(export_earnings_eur, 4),
        "co2_avoided_kg": round(co2_avoided_kg, 4),
    }
