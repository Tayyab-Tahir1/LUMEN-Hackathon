"""City-parameterised climate/interconnector presets (docs/briefs/S8-pilot-scenarios.md item 5):
`heatwave`, `dana_flood`, and a generalised `interconnector_loss`.

New file, alongside (not editing) `scenarios/library.py` -- `lumen-s8-sim` owns that module this
round. `PRESETS` here is merged into the single id -> `LibraryPreset` map in `api.registry`
(this worker's file), the same way `scenarios/library.py`'s own `PRESETS` already is.

Unlike every preset in `scenarios/library.py`/`scenarios/base.py` (each hardcodes one constant
temperature regardless of which city's cells it runs against -- a documented, pre-existing
simplification `scenarios/library.py`'s own module docstring calls out for `lviv_strike`), the two
new presets here read their design temperature from the CITY's own profile
(`citypack.registry.CityConfig.climate`, patched onto `city.json`) via `city_meta`, exactly what
`scenarios.applicability.parameterise`'s docstring requires. They are still gated to the cities
they are actually applicable for by `scenarios.applicability.PRESET_APPLICABILITY` -- this module builds a
`Scenario` for whatever `City` it is handed; whether that call should happen at all for a given
city is `applicability.evaluate`'s job, enforced in `api.registry`/routes, not here.
"""

from __future__ import annotations

from datetime import datetime

from lumen_sim.data.loaders import city_meta
from lumen_sim.domain import City
from lumen_sim.engine.clock import TICKS_PER_HOUR
from lumen_sim.engine.hazards import HazardEvent, RestorationCurve
from lumen_sim.scenarios.assets import citywide_demand_kw
from lumen_sim.scenarios.base import Scenario, restoration_ordered_districts
from lumen_sim.scenarios.library import LibraryPreset

# heatwave -- multi-day heat, staged cell trips from transformer/cable thermal stress rather than a
# hazard at t=0 (brief: "genset and transformer derating, elevated fault rate -> staged cell
# outages"). No fault-rate/transformer-thermal model exists in this domain -- the staged outage is
# a documented proxy (same convention `chp_loss` already uses for its own missing CHP-asset model),
# sized and timed as assumptions, not measurements (docs/DATA.md).
HEATWAVE_HORIZON_H = 96  # 4 days, "multi-day >= design_hot_c" per the brief
HEATWAVE_FAULT_START_H = 30  # thermal stress accumulates over roughly a day and a half of heat
HEATWAVE_BLACKOUT_FRACTION = 0.25  # "elevated fault rate", a minority of districts -- not a full blackout
HEATWAVE_RESTORATION_START_H = 40
HEATWAVE_STAGE_TICKS = 12  # 3h per district
# Anchor date used for every city this preset runs on (documented simplification, same convention
# `lviv_strike`'s module docstring already makes for reusing one event's pattern elsewhere): the
# verified AEMET Valencia-Airport record, 46.8 C on 10 Aug 2023, 3.4 C above the prior 43.4 C
# record (6 Jul 1986) -- confirmed this round via AEMET-sourced reporting, not merely assumed.
HEATWAVE_ANCHOR_DATE = datetime(2023, 8, 10, 15, 0)


def heatwave(city: City) -> Scenario:
    """Multi-day heat at the city's own `design_hot_c`; staged partial outages from thermal stress
    on a minority of districts, not a full blackout."""
    climate = city_meta(city.id).get("climate", {}) or {}
    design_hot_c = climate.get("design_hot_c")
    if design_hot_c is None:
        raise ValueError(
            f"heatwave preset needs a design_hot_c in {city.id}'s climate profile "
            "(scenarios.applicability.evaluate should have already excluded this city)"
        )
    n_ticks = HEATWAVE_HORIZON_H * TICKS_PER_HOUR
    ordered_districts = restoration_ordered_districts(city)
    n_affected = max(1, round(len(ordered_districts) * HEATWAVE_BLACKOUT_FRACTION))
    affected_districts = ordered_districts[:n_affected]
    affected_ids = frozenset(d.id for d in affected_districts)
    affected_cells = frozenset(c.id for c in city.cells if c.district_id in affected_ids)
    stages = tuple(
        frozenset(c.id for c in city.cells if c.district_id == d.id) for d in affected_districts
    )
    event = HazardEvent(
        trigger_tick=HEATWAVE_FAULT_START_H * TICKS_PER_HOUR,
        affected_cell_ids=affected_cells,
        curve=RestorationCurve.STAGED,
        restoration_start_tick=HEATWAVE_RESTORATION_START_H * TICKS_PER_HOUR,
        stages=stages,
        stage_ticks=HEATWAVE_STAGE_TICKS,
    )
    return Scenario(
        city_id=city.id,
        start=HEATWAVE_ANCHOR_DATE,
        horizon_h=HEATWAVE_HORIZON_H,
        weather_series_c=tuple(design_hot_c for _ in range(n_ticks)),
        hazard_events=(event,),
        controller_name="valencia_gensets_only",
        seed=42,
    )


# dana_flood -- Valencia, 29 Oct 2024 DANA (Depresion Aislada en Niveles Altos): verified this round
# (therealnews.com, Guy Carpenter post-event report, Wikipedia "2024 Spanish floods"/"Paiporta") --
# 300mm+ rain in 4h in parts of the province (Chiva ~500mm in 8h); the Rambla del Poyo (Poyo ravine)
# overflowed south of Valencia city, flooding Paiporta and neighbouring municipalities; 222 deaths
# province-wide (~60 in Paiporta alone). Grid impact (Iberdrola/i-DE press release): 7 substations
# needed emergency work, ~180,000 customers affected, 100% restored within 72h short-term (longer-
# term: ~20 substations refurbished, 108,000+ smart meters, ~2bn EUR planned regional investment
# through 2031, per transformer-magazine.com -- not modelled here, this preset is the acute event).
#
# No cell carries elevation data in this domain model (`domain.cells.Cell` has no elevation field),
# so "pick the flooded cells from elevation if available, otherwise from proximity to the ... Poyo
# ravine south of the city" (brief) uses the "otherwise": the southernmost (lowest `centroid_lat`)
# fraction of the city's cells stand in for the flood-prone low-lying area -- a documented
# assumption (docs/DATA.md), not a hydrological model.
DANA_HORIZON_H = 96
DANA_TEMP_C = 18.0  # late-Oct Mediterranean evening; not a thermal-stress scenario (mirrors
# valencia_blackout's convention)
DANA_TRIGGER_H = 4  # the real event's rainfall onset was rapid (300mm+ within 4h)
DANA_FLOOD_FRACTION = 0.30  # documented assumption: the southernmost fraction of cells "near the ravine"
DANA_RESTORATION_START_H = 24
DANA_STAGE_TICKS = 16  # 4h per stage -- flood damage needs drying/inspection, not just reconnecting
# (matches storm_multiday's slower-than-coldsnap crew pace)
DANA_ANCHOR_DATE = datetime(2024, 10, 29, 18, 0)
# S8 pilot fix round 2 item 6: staging by district_id (the original approach, matching
# storm_multiday's convention) collapsed to a SINGLE stage on the real Valencia pack -- all 40
# affected cells (the southernmost 30%) happen to fall inside one district (pobles-del-sud), so
# "staged, south-to-north restoration" was vacuously true (a 1-stage restoration is not staged).
# Staging directly by latitude band over the sorted affected-cell list, ignoring district
# boundaries entirely, guarantees a real multi-stage, south-to-north restoration regardless of how
# the affected cells happen to cluster into districts.
DANA_MIN_STAGES = 4


def _latitude_band_stages(cells_south_first: list, min_stages: int) -> tuple[frozenset[str], ...]:
    """Splits an already south-to-north-sorted cell list into up to `min_stages` roughly-equal,
    contiguous latitude bands -- restoration proceeds band by band in that order."""
    n_cells = len(cells_south_first)
    n_stages = min(min_stages, n_cells)
    if n_stages == 0:
        return ()
    return tuple(
        frozenset(
            c.id for c in cells_south_first[(i * n_cells) // n_stages : ((i + 1) * n_cells) // n_stages]
        )
        for i in range(n_stages)
    )


def dana_flood(city: City) -> Scenario:
    """Flash flood at t=`DANA_TRIGGER_H`: the southernmost fraction of the city's cells (a
    documented proxy for the Poyo-ravine-adjacent low-lying area) are de-energised, restored in
    `DANA_MIN_STAGES` latitude-band stages, strictly south to north."""
    n_ticks = DANA_HORIZON_H * TICKS_PER_HOUR
    cells_south_first = sorted(city.cells, key=lambda c: (c.centroid_lat, c.centroid_lon))
    n_affected = max(1, round(len(cells_south_first) * DANA_FLOOD_FRACTION))
    affected_cells = cells_south_first[:n_affected]
    affected_ids = frozenset(c.id for c in affected_cells)
    stages = _latitude_band_stages(affected_cells, DANA_MIN_STAGES)
    event = HazardEvent(
        trigger_tick=DANA_TRIGGER_H * TICKS_PER_HOUR,
        affected_cell_ids=affected_ids,
        curve=RestorationCurve.STAGED,
        restoration_start_tick=DANA_RESTORATION_START_H * TICKS_PER_HOUR,
        stages=stages,
        stage_ticks=DANA_STAGE_TICKS,
    )
    return Scenario(
        city_id=city.id,
        start=DANA_ANCHOR_DATE,
        horizon_h=DANA_HORIZON_H,
        weather_series_c=tuple(DANA_TEMP_C for _ in range(n_ticks)),
        hazard_events=(event,),
        controller_name="valencia_gensets_only",
        seed=42,
    )


# interconnector_loss -- generalises `scenarios.library.estlink_import_cap` (which stays as-is, the
# Tallinn-specific 2024-12-25 Estlink 2 instance) to any city with a documented interconnector: no
# cell loses grid, the whole city is throttled to a retained-capacity fraction. No other city's real
# retained-capacity fraction after a real interconnector fault was sourced this round, so every city
# uses Estlink 2's real post-trip figure (~35.2%, `estlink_import_cap`'s own
# `ESTLINK_CAPACITY_RETAINED_FRACTION`) as a documented, explicitly-labelled generalisation, not a
# separately-sourced number for Fenno-Skan/INELFE.
INTERCONNECTOR_LOSS_HORIZON_H = 48
INTERCONNECTOR_LOSS_RETAINED_FRACTION = 358.0 / 1016.0  # ~0.352, generalised from Estlink 2's real figure
# Ambient condition while an import-capacity loss bites: each city's own design-cold temperature
# (a winter capacity crunch is the stressful case for an import-constrained city), falling back to
# a mild default for a city with no climate profile at all.
_DEFAULT_AMBIENT_TEMP_C = 0.0
# No committed pack has a baseline controller of its own beyond these three; `tallinn_line_rotation`
# is the generic deficit-driven rotation baseline (city-agnostic despite its name, like
# `scenarios.base.tallinn_coldsnap`/`lviv_strike`) and is the fallback for any other city.
_BASELINE_CONTROLLER_BY_CITY: dict[str, str] = {
    "valencia": "valencia_gensets_only",
}
_FALLBACK_BASELINE_CONTROLLER = "tallinn_line_rotation"


def _baseline_controller_for(city_id: str) -> str:
    return _BASELINE_CONTROLLER_BY_CITY.get(city_id, _FALLBACK_BASELINE_CONTROLLER)


def interconnector_loss(city: City) -> Scenario:
    """No cell hazard; the whole city is throttled to a generalised retained-import-capacity
    fraction, at that city's own design-cold ambient temperature."""
    climate = city_meta(city.id).get("climate", {}) or {}
    temp_c = climate.get("design_cold_c", _DEFAULT_AMBIENT_TEMP_C)
    n_ticks = INTERCONNECTOR_LOSS_HORIZON_H * TICKS_PER_HOUR
    cap_kw = INTERCONNECTOR_LOSS_RETAINED_FRACTION * citywide_demand_kw(city, temp_c)
    return Scenario(
        city_id=city.id,
        start=datetime(2026, 1, 15, 12, 0),
        horizon_h=INTERCONNECTOR_LOSS_HORIZON_H,
        weather_series_c=tuple(temp_c for _ in range(n_ticks)),
        hazard_events=(),
        controller_name=_baseline_controller_for(city.id),
        seed=42,
        grid_import_cap_kw=cap_kw,
    )


PRESETS: dict[str, LibraryPreset] = {
    "heatwave": LibraryPreset(
        id="heatwave",
        event_name="Iberian summer heatwave",
        event_date="Jul 2022 / Aug 2023 (Spain heatwave records)",
        narrative=(
            "Multi-day heat at the city's own design-hot temperature: cooling load rises through "
            "the event while no fault-rate/transformer-thermal model exists in this domain, so a "
            "minority of districts trip in a staged, documented proxy for heat-driven equipment "
            "failure rather than a modelled thermal fault. Baseline is gensets-only, the closest "
            "real analogue for a Spanish grid operator's hot-weather response."
        ),
        as_happened_summary=(
            "Spain set national and regional heat records in Jul 2022 and Aug 2023; Valencia "
            "Airport recorded 46.8 C on 10 Aug 2023 (AEMET), 3.4 C above the prior 1986 record."
        ),
        current_practice_baseline="valencia_gensets_only",
        build=heatwave,
    ),
    "dana_flood": LibraryPreset(
        id="dana_flood",
        event_name="Valencia DANA flash flood",
        event_date="2024-10-29",
        narrative=(
            "Flash flood de-energises the southernmost fraction of the city's cells (a documented "
            "proxy for the Poyo-ravine-adjacent low-lying area -- no cell carries elevation data "
            "in this domain model), restored in a staged, south-to-north order over several days. "
            "Baseline is gensets-only, matching Spain's real emergency-restoration practice."
        ),
        as_happened_summary=(
            "300mm+ rain in 4h in parts of Valencia province (Chiva ~500mm in 8h); the Rambla del "
            "Poyo overflowed south of the city, flooding Paiporta and neighbouring municipalities "
            "(222 deaths province-wide). Grid impact: 7 substations needed emergency work, "
            "~180,000 customers affected, fully restored within 72h (Iberdrola/i-DE)."
        ),
        current_practice_baseline="valencia_gensets_only",
        build=dana_flood,
    ),
    "interconnector_loss": LibraryPreset(
        id="interconnector_loss",
        event_name="Interconnector import-capacity loss",
        event_date="generalised from Estlink 2, 2024-12-25",
        narrative=(
            "No cell loses grid; the whole city is throttled to a retained-import-capacity "
            "fraction generalised from Estlink 2's real post-trip figure (no other city's real "
            "retained-capacity fraction after a real fault was sourced this round), at that city's "
            "own design-cold ambient temperature."
        ),
        as_happened_summary=(
            "Generalisation of the Estlink 2 trip (see estlink_import_cap): Baltic import capacity "
            "fell from ~1016 MW to ~358 MW (~35.2%) after a suspected anchor-drag fault."
        ),
        current_practice_baseline="tallinn_line_rotation",
        build=interconnector_loss,
    ),
}
