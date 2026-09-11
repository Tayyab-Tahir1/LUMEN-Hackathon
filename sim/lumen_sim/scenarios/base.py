"""`Scenario` plus the two S2 presets: `tallinn_coldsnap` and `lviv_strike`.

Presets take a loaded `City` (not just a city id) because their hazard events reference real cell
ids -- staged restoration by district, in particular, needs the city's actual district/cell
membership. Other presets (Valencia replay, Estlink, storm, ...) come in S8 per docs/PLAN.md.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from lumen_sim.domain import City, Tier
from lumen_sim.engine.clock import TICKS_PER_HOUR
from lumen_sim.engine.hazards import HazardEvent, RestorationCurve
from lumen_sim.engine.restoration import RestorationSequencer

# tallinn_coldsnap
COLDSNAP_HORIZON_H = 72
COLDSNAP_TEMP_C = -25.0
COLDSNAP_BLACKOUT_START_H = 6
COLDSNAP_RESTORATION_START_H = 30
COLDSNAP_STAGE_TICKS = 8  # 2 hours per district brought back online

# lviv_strike
LVIV_STRIKE_HORIZON_H = 24
LVIV_STRIKE_TEMP_C = 5.0
LVIV_STRIKE_SUBSTATIONS_LOST = 2


@dataclass(frozen=True)
class Scenario:
    """A fully-specified, reproducible run: which city, when, how long, what weather and hazard
    events occur, which controller replays it, and the seed for any randomised elements.
    """

    city_id: str
    start: datetime
    horizon_h: float
    weather_series_c: tuple[float, ...]
    hazard_events: tuple[HazardEvent, ...]
    controller_name: str
    seed: int
    grid_import_cap_kw: float | None = None  # H3: None = unlimited import (no scenario sets one)
    damaged_edges: frozenset[frozenset[str]] = frozenset()  # no S2 preset damages feeder edges


def _restoration_ordered_districts(city: City) -> list:
    """H4: districts restore in tier-priority order (a district hosting a T0-D/T0 site comes
    back first), via the real `RestorationSequencer` -- not raw district-id order. District ids
    stand in for `RestorationSequencer.restoration_order`'s per-cell keys here since physical
    black-start happens substation (district) by substation, not cell by cell.
    """
    tiers_by_cell: dict[str, set[Tier]] = {}
    for site in city.sites:
        tiers_by_cell.setdefault(site.cell_id, set()).add(site.tier)

    district_tiers: dict[str, frozenset[Tier]] = {}
    for district in city.districts:
        cells_in_district = [c for c in city.cells if c.district_id == district.id]
        tiers: set[Tier] = set()
        for cell in cells_in_district:
            tiers |= tiers_by_cell.get(cell.id, set())
        district_tiers[district.id] = frozenset(tiers)

    ordered_ids = RestorationSequencer(recharge_cap_kw=0.0).restoration_order(district_tiers)
    by_id = {d.id: d for d in city.districts}
    return [by_id[did] for did in ordered_ids]


def tallinn_coldsnap(city: City) -> Scenario:
    """-25C, 72h, full blackout at t=6h, staged (district-by-district) restoration from t=30h."""
    n_ticks = COLDSNAP_HORIZON_H * TICKS_PER_HOUR
    all_cell_ids = frozenset(c.id for c in city.cells)
    stages = tuple(
        frozenset(c.id for c in city.cells if c.district_id == district.id)
        for district in _restoration_ordered_districts(city)
    )
    event = HazardEvent(
        trigger_tick=COLDSNAP_BLACKOUT_START_H * TICKS_PER_HOUR,
        affected_cell_ids=all_cell_ids,
        curve=RestorationCurve.STAGED,
        restoration_start_tick=COLDSNAP_RESTORATION_START_H * TICKS_PER_HOUR,
        stages=stages,
        stage_ticks=COLDSNAP_STAGE_TICKS,
    )
    return Scenario(
        city_id=city.id,
        start=datetime(2026, 1, 15, 0, 0),
        horizon_h=COLDSNAP_HORIZON_H,
        weather_series_c=tuple(COLDSNAP_TEMP_C for _ in range(n_ticks)),
        hazard_events=(event,),
        controller_name="tallinn_line_rotation",
        seed=42,
    )


def lviv_strike(city: City) -> Scenario:
    """Two substations lost -> partial grid, 24h, no restoration inside the horizon.

    OSM `power=substation` sites carry no demand and are excluded from the domain model, so
    "substation lost" is represented as the two most populous cells (deterministic tie-break by
    id) losing grid for the full scenario -- a documented simplification (see docs/DATA.md).
    """
    n_ticks = LVIV_STRIKE_HORIZON_H * TICKS_PER_HOUR
    ranked_cells = sorted(city.cells, key=lambda c: (-c.population_estimate, c.id))
    affected = frozenset(c.id for c in ranked_cells[:LVIV_STRIKE_SUBSTATIONS_LOST])
    event = HazardEvent(
        trigger_tick=0,
        affected_cell_ids=affected,
        curve=RestorationCurve.STEP,
        restoration_start_tick=n_ticks,  # beyond the horizon: no restoration within this replay
    )
    return Scenario(
        city_id=city.id,
        start=datetime(2026, 1, 15, 0, 0),
        horizon_h=LVIV_STRIKE_HORIZON_H,
        weather_series_c=tuple(LVIV_STRIKE_TEMP_C for _ in range(n_ticks)),
        hazard_events=(event,),
        controller_name="lviv_groups_diesel",
        seed=42,
    )
