"""Historical case library (docs/PLAN.md §6.4): one `LibraryPreset` per real event, each wrapping a
`Scenario` builder with "as happened" narrative fields and the current-practice baseline the API's
replay compares Lumen against. Every preset here runs on the Tallinn twin -- city presets for the
real Lviv/Valencia geography come in S8 (docs/PLAN.md), so this is "the event's pattern replayed on
Tallinn", the same documented simplification `scenarios.base.lviv_strike` already makes.

`PRESETS` is the single registry the API layer looks up any preset (existing S2 ones included) by
id from, so it re-exports `tallinn_coldsnap`/`lviv_strike` rather than duplicating them.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from lumen_sim.domain import City
from lumen_sim.engine.clock import TICKS_PER_HOUR
from lumen_sim.engine.hazards import HazardEvent, RestorationCurve
from lumen_sim.scenarios.assets import citywide_demand_kw
from lumen_sim.scenarios.base import (
    Scenario,
    lviv_strike,
    restoration_ordered_districts,
    tallinn_coldsnap,
)

# valencia_blackout -- Iberian Peninsula blackout, 28 Apr 2025: total loss ~10:33 CEST, most of
# Spain/Portugal restored within ~10 h (ENTSO-E interim report: overvoltage + cascading generation
# trips, 22 follow-up recommendations). Modelled as an instantaneous total blackout with a linear
# (not staged) restoration, since the real event restored region-by-region on a transmission
# timescale this cell-level model does not represent -- a straight-line ramp is the documented
# simplification.
VALENCIA_HORIZON_H = 16
VALENCIA_TEMP_C = 18.0  # late-April Iberian afternoon; not a thermal-stress scenario
VALENCIA_RESTORATION_DURATION_H = 10

# cyber_scada -- Ukraine 2015 (BlackEnergy, ~30 substations, ~230k people, 1-6 h) / Industroyer
# 2016 (~1/5 of Kyiv, ~1 h): remote breakers tripped by an attacker, not a physical hazard. Modelled
# like `lviv_strike`'s substation proxy (no `power=substation` demand in the domain model): the N
# most populous cells lose grid, deterministic tie-break by id, restored after a short outage. A
# full replay of this preset should also wrap the controller in `engine.degraded.DegradedController`
# for the affected cells (stale SCADA, breakers uncontrollable) -- that wiring belongs to the API
# run-lifecycle layer (it wraps whichever controller a run picks), not to the scenario definition.
CYBER_SCADA_HORIZON_H = 12
CYBER_SCADA_TEMP_C = 2.0
CYBER_SCADA_CELLS_LOST = 3
CYBER_SCADA_OUTAGE_H = 4  # within Ukraine 2015/2016's 1-6 h range
# S4-fixes H2: the breaker trip itself is sudden, but attacker reconnaissance/pre-positioning
# (BlackEnergy's staged intrusion) gives a real precursor window -- the risk engine's cyber
# indicator ramps up over this lead time (`scenarios.risk_timeline`), not literally at tick 0.
CYBER_SCADA_LEAD_H = 2

# estlink_import_cap -- Estlink 2 trip, 25 Dec 2024: Baltic import capacity fell from ~1016 MW to
# ~358 MW (35.2 %), repaired over months. No cell loses grid; the whole city is throttled to what
# the reduced interconnector can still deliver, so `TallinnLineRotation` has a real deficit to
# rotate-shed. The horizon is a demo-scale 48 h, not "months to repair": the interconnector outage
# itself does not resolve inside a replay window a person will sit through, so this preset shows the
# sustained-shortfall pattern rather than the literal repair timeline.
ESTLINK_HORIZON_H = 48
ESTLINK_TEMP_C = -5.0
ESTLINK_CAPACITY_RETAINED_FRACTION = 358.0 / 1016.0  # ~0.352, the real post-trip retained fraction

# storm_multiday -- Estonia storms, Oct 2006 (42k customers, ~8 days to full restoration) and Oct
# 2023 (52k customers at peak). Staged, district-by-district restoration crew-limited over several
# days, at mild (non-cold-snap) temperature so the storm's own restoration curve is what's on
# display, not cold-driven demand. Horizon and stage length are demo-scale (a person can watch a
# multi-day restoration unfold in an 84 h replay); the real event's 8-day tail is the anchor, not a
# literal target. Baseline `lviv_groups_diesel`: rotating-group + diesel-hub practice is the closest
# fit to Elektrilevi's real crew-limited, staged storm response (rather than the pure deficit-driven
# rotation `tallinn_line_rotation` models for a capacity shortfall).
STORM_MULTIDAY_HORIZON_H = 84
STORM_MULTIDAY_TEMP_C = 4.0
STORM_MULTIDAY_BLACKOUT_FRACTION = 0.4  # fraction of the city's districts affected, not all of it
STORM_MULTIDAY_RESTORATION_START_H = 12
STORM_MULTIDAY_STAGE_TICKS = 16  # 4 hours per district, slower than the coldsnap's crew pace

# aging_cable -- Tallinn's 1966-vintage HV cable failure (a documented finding, docs/DATA.md):
# single-district loss, >10,000 households affected, repaired over roughly a day once a crew is
# dispatched (not a multi-day storm -- one known fault, not widespread damage).
AGING_CABLE_HORIZON_H = 30
AGING_CABLE_TEMP_C = 0.0
AGING_CABLE_REPAIR_START_H = 18
AGING_CABLE_REPAIR_DURATION_H = 6

# chp_loss -- district-heating/CHP loss compounding a cold snap (docs/PLAN.md §6.2): no CHP asset
# exists in the domain model yet (heating demand is folded into `synth_loads`'s district-heating-aware
# term, not a separate dispatchable plant), so this preset is a documented proxy -- it reuses the
# coldsnap's blackout/restoration timing and temperature and only differs in narrative framing: the
# same electrical loss, read as "the heat network's electric drivers (circulation pumps) go down
# with it," per docs/ENGINE.md's "Known simplifications" style. A real CHP outage model is future work.


@dataclass(frozen=True)
class LibraryPreset:
    """One historical event: its `Scenario` builder plus "as happened" narrative fields.

    `demo`/`limitation` (S8, Opus review decision, Lumen supervisor fable): `demo=False` plus a
    `limitation` string lets `GET /replays` and the replay narrative warn a viewer instead of
    presenting a zero-delta result as a normal win. `estlink_import_cap` carried it until S9 wired
    grid-connected DER dispatch (docs/ENGINE.md "Grid-connected DER"); no preset needs it today.

    `proxy` (S8, Opus review MEDIUM #10): `chp_loss` runs the exact same scenario as
    `tallinn_coldsnap` (`build=chp_loss` returns `tallinn_coldsnap(city)` unchanged) -- there is no
    CHP asset in the domain model yet, so only the narrative framing differs, not the underlying
    numbers. `proxy=True` says so explicitly rather than letting a viewer discover two presets are
    byte-identical on their own. Building a real compounding CHP effect is future work, not done
    here (documented as out of scope for this fix, not silently deferred).
    """

    id: str
    event_name: str
    event_date: str
    narrative: str
    as_happened_summary: str
    current_practice_baseline: str
    build: Callable[[City], Scenario]
    demo: bool = True
    limitation: str | None = None
    proxy: bool = False


def valencia_blackout(city: City) -> Scenario:
    """Total blackout at t=0, ~10 h linear restoration (Iberian 28 Apr 2025 anchor)."""
    n_ticks = VALENCIA_HORIZON_H * TICKS_PER_HOUR
    all_cell_ids = frozenset(c.id for c in city.cells)
    event = HazardEvent(
        trigger_tick=0,
        affected_cell_ids=all_cell_ids,
        curve=RestorationCurve.LINEAR,
        restoration_start_tick=0,
        restoration_duration_ticks=VALENCIA_RESTORATION_DURATION_H * TICKS_PER_HOUR,
    )
    return Scenario(
        city_id=city.id,
        start=datetime(2025, 4, 28, 10, 30),
        horizon_h=VALENCIA_HORIZON_H,
        weather_series_c=tuple(VALENCIA_TEMP_C for _ in range(n_ticks)),
        hazard_events=(event,),
        controller_name="valencia_gensets_only",
        seed=42,
    )


def cyber_scada(city: City) -> Scenario:
    """SCADA-triggered breaker loss at the most populous cells, restored after a short outage
    (Ukraine 2015/Industroyer 2016 anchor)."""
    n_ticks = CYBER_SCADA_HORIZON_H * TICKS_PER_HOUR
    ranked_cells = sorted(city.cells, key=lambda c: (-c.population_estimate, c.id))
    affected = frozenset(c.id for c in ranked_cells[:CYBER_SCADA_CELLS_LOST])
    trigger_tick = CYBER_SCADA_LEAD_H * TICKS_PER_HOUR
    event = HazardEvent(
        trigger_tick=trigger_tick,
        affected_cell_ids=affected,
        curve=RestorationCurve.STEP,
        restoration_start_tick=trigger_tick + CYBER_SCADA_OUTAGE_H * TICKS_PER_HOUR,
    )
    return Scenario(
        city_id=city.id,
        start=datetime(2015, 12, 23, 14, 0),
        horizon_h=CYBER_SCADA_HORIZON_H,
        weather_series_c=tuple(CYBER_SCADA_TEMP_C for _ in range(n_ticks)),
        hazard_events=(event,),
        controller_name="tallinn_line_rotation",
        seed=42,
    )


def estlink_import_cap(city: City) -> Scenario:
    """No cell hazard; the whole city is throttled to Estlink 2's retained import capacity."""
    n_ticks = ESTLINK_HORIZON_H * TICKS_PER_HOUR
    cap_kw = ESTLINK_CAPACITY_RETAINED_FRACTION * citywide_demand_kw(city, ESTLINK_TEMP_C)
    return Scenario(
        city_id=city.id,
        start=datetime(2024, 12, 25, 12, 0),
        horizon_h=ESTLINK_HORIZON_H,
        weather_series_c=tuple(ESTLINK_TEMP_C for _ in range(n_ticks)),
        hazard_events=(),
        controller_name="tallinn_line_rotation",
        seed=42,
        grid_import_cap_kw=cap_kw,
    )


def storm_multiday(city: City) -> Scenario:
    """Partial blackout at t=0, staged district-by-district restoration over several days
    (Estonia storms 2006/2023 anchor)."""
    n_ticks = STORM_MULTIDAY_HORIZON_H * TICKS_PER_HOUR
    ordered_districts = restoration_ordered_districts(city)
    n_affected = max(1, round(len(ordered_districts) * STORM_MULTIDAY_BLACKOUT_FRACTION))
    affected_districts = ordered_districts[:n_affected]
    affected_ids = frozenset(d.id for d in affected_districts)
    affected_cells = frozenset(c.id for c in city.cells if c.district_id in affected_ids)
    stages = tuple(
        frozenset(c.id for c in city.cells if c.district_id == district.id)
        for district in affected_districts
    )
    event = HazardEvent(
        trigger_tick=0,
        affected_cell_ids=affected_cells,
        curve=RestorationCurve.STAGED,
        restoration_start_tick=STORM_MULTIDAY_RESTORATION_START_H * TICKS_PER_HOUR,
        stages=stages,
        stage_ticks=STORM_MULTIDAY_STAGE_TICKS,
    )
    return Scenario(
        city_id=city.id,
        start=datetime(2023, 10, 22, 6, 0),
        horizon_h=STORM_MULTIDAY_HORIZON_H,
        weather_series_c=tuple(STORM_MULTIDAY_TEMP_C for _ in range(n_ticks)),
        hazard_events=(event,),
        controller_name="lviv_groups_diesel",
        seed=42,
    )


def aging_cable(city: City) -> Scenario:
    """One district loses supply at t=0, repaired after a documented crew-dispatch delay
    (Tallinn 1966 HV cable failure anchor)."""
    n_ticks = AGING_CABLE_HORIZON_H * TICKS_PER_HOUR
    ordered_districts = restoration_ordered_districts(city)
    # The lowest-priority (last-restored-in-a-multi-district-event) district stands in for "one
    # ageing feeder, picked deterministically" -- any single district would do; this just avoids
    # coincidentally picking the same district `storm_multiday` affects first.
    target_district = ordered_districts[-1]
    affected = frozenset(c.id for c in city.cells if c.district_id == target_district.id)
    event = HazardEvent(
        trigger_tick=0,
        affected_cell_ids=affected,
        curve=RestorationCurve.LINEAR,
        restoration_start_tick=AGING_CABLE_REPAIR_START_H * TICKS_PER_HOUR,
        restoration_duration_ticks=AGING_CABLE_REPAIR_DURATION_H * TICKS_PER_HOUR,
    )
    return Scenario(
        city_id=city.id,
        start=datetime(1966, 2, 10, 8, 0),
        horizon_h=AGING_CABLE_HORIZON_H,
        weather_series_c=tuple(AGING_CABLE_TEMP_C for _ in range(n_ticks)),
        hazard_events=(event,),
        controller_name="tallinn_line_rotation",
        seed=42,
    )


def chp_loss(city: City) -> Scenario:
    """Documented proxy for compounding district-heating/CHP loss during a cold snap: no CHP asset
    exists in the domain model, so this reuses `tallinn_coldsnap`'s blackout/restoration timing --
    only the narrative framing differs (see the module docstring above)."""
    return tallinn_coldsnap(city)


PRESETS: dict[str, LibraryPreset] = {
    "tallinn_coldsnap": LibraryPreset(
        id="tallinn_coldsnap",
        event_name="Tallinn cold snap",
        event_date="Jan 2026 (synthetic, Texas Uri 2021 / Tallinn winter design anchor)",
        narrative=(
            "-25C for 72h: heating demand spikes, EV usable capacity falls, gensets run until fuel "
            "runs out. Current practice (deficit-driven line rotation) never uses gensets or V2G by "
            "design; Lumen's coordinated dispatch is compared against it."
        ),
        as_happened_summary=(
            "Synthetic design-basis event, not a literal historical replay; anchored to Texas Uri "
            "2021's demand/generation stress pattern applied to a Tallinn winter."
        ),
        current_practice_baseline="tallinn_line_rotation",
        build=tallinn_coldsnap,
    ),
    "lviv_strike": LibraryPreset(
        id="lviv_strike",
        event_name="Lviv strike campaign",
        event_date="2022-2025 (Ukraine strike campaigns)",
        narrative=(
            "Two substations lost for the full 24h replay, modelled as the two most populous cells "
            "losing grid (no substation demand node in the domain model). Baseline is the group + "
            "diesel-hub practice Ukrainian DSOs actually run under strike conditions."
        ),
        as_happened_summary=(
            "Ukraine's 2022-2025 strike campaigns against substations forced repeated rotating "
            "group outages with diesel-hub backup for critical sites."
        ),
        current_practice_baseline="lviv_groups_diesel",
        build=lviv_strike,
    ),
    "valencia_blackout": LibraryPreset(
        id="valencia_blackout",
        event_name="Iberian Peninsula blackout",
        event_date="2025-04-28",
        narrative=(
            "Total system blackout at t=0, linear restoration over ~10h (the real event restored "
            "region-by-region on a transmission timescale this cell model approximates as a ramp). "
            "Baseline is gensets-only, matching Spain's hospital-genset-led real response."
        ),
        as_happened_summary=(
            "~10:33 CEST total loss across Spain and Portugal; overvoltage and cascading generator "
            "trips (ENTSO-E interim report, 22 follow-up recommendations); most areas restored "
            "within about 10 hours."
        ),
        current_practice_baseline="valencia_gensets_only",
        build=valencia_blackout,
    ),
    "cyber_scada": LibraryPreset(
        id="cyber_scada",
        event_name="Ukraine SCADA cyberattack",
        event_date="2015-12-23 / 2016-12-17 (BlackEnergy / Industroyer)",
        narrative=(
            "Attacker-tripped breakers at the most populous cells, restored after a short outage. "
            "A full replay should additionally wrap the controller in "
            "`engine.degraded.DegradedController` for the affected cells (stale SCADA, "
            "uncontrollable remote breakers) -- that wiring is the API run-lifecycle's job."
        ),
        as_happened_summary=(
            "BlackEnergy (2015): ~30 substations, ~230,000 people, 1-6h outages via remote breaker "
            "trips. Industroyer (2016): ~1/5 of Kyiv, ~1h, purpose-built grid malware."
        ),
        current_practice_baseline="tallinn_line_rotation",
        build=cyber_scada,
    ),
    "estlink_import_cap": LibraryPreset(
        id="estlink_import_cap",
        event_name="Estlink 2 interconnector trip",
        event_date="2024-12-25",
        narrative=(
            "No cell loses grid; the whole city is throttled to Estlink 2's retained import "
            "capacity (~35%) for a demo-scale 48h window, not the real months-long repair. The "
            "deficit is 421 MW (662 MW at the 18:00 peak). Current practice's line rotation cuts "
            "no cell here -- almost every Tallinn cell hosts a critical site, so nothing is "
            "eligible -- and all of its shed is pro-rata import-cap shedding, T4 up. Lumen runs "
            "grid-connected DER against the cap: 43 MW of gensets offsetting their own host sites "
            "and 5-7 MW of V2G on day 1 (packs then sit at reserve: nothing charges while load is "
            "shed). Small against the deficit, but it lands on the marginal layer: unserved "
            "essential load falls from 775 to 147 MWh (T3 essential 719 -> 92 MWh), all of the "
            "remainder at the evening peak. Comfort shed is unchanged (18.7 GWh). Rotation hours "
            "avoided is zero by construction; the KPI is unserved MWh by tier."
        ),
        as_happened_summary=(
            "Baltic import capacity fell from ~1016 MW to ~358 MW after a suspected anchor-drag "
            "fault; repair took months, forcing sustained import-constrained operation."
        ),
        current_practice_baseline="tallinn_line_rotation",
        build=estlink_import_cap,
    ),
    "storm_multiday": LibraryPreset(
        id="storm_multiday",
        event_name="Estonia multi-day storm",
        event_date="Oct 2006 / Oct 2023",
        narrative=(
            "Staged, crew-limited district-by-district restoration over several days at mild "
            "temperature, so the storm's own restoration curve (not cold-driven demand) is on "
            "display. Baseline is the rotating-group + diesel practice, the closest real analogue "
            "to crew-limited staged storm response."
        ),
        as_happened_summary=(
            "Oct 2006: ~42,000 customers, up to 8 days to full restoration. Oct 2023: ~52,000 "
            "customers at peak. Both crew-limited, multi-day restorations."
        ),
        current_practice_baseline="lviv_groups_diesel",
        build=storm_multiday,
    ),
    "aging_cable": LibraryPreset(
        id="aging_cable",
        event_name="Tallinn ageing HV cable failure",
        event_date="1966 (historical anchor; recurring finding in current asset-age data)",
        narrative=(
            "One district loses supply at t=0, restored after a documented crew-dispatch delay -- "
            "a single known fault, not widespread storm damage."
        ),
        as_happened_summary=(
            "A 1966-vintage HV cable failure took out supply to more than 10,000 households in one "
            "district; ageing-asset failure probability is tracked per district (docs/DATA.md)."
        ),
        current_practice_baseline="tallinn_line_rotation",
        build=aging_cable,
    ),
    "chp_loss": LibraryPreset(
        id="chp_loss",
        event_name="District-heating/CHP loss (cold-snap compound)",
        event_date="Jan 2026 (synthetic, compounding tallinn_coldsnap)",
        narrative=(
            "No CHP asset exists in the domain model yet, so this preset reuses "
            "tallinn_coldsnap's blackout/restoration timing and temperature as a documented proxy: "
            "the same electrical loss, read as the heat network's electric drivers (circulation "
            "pumps) failing with it. A real CHP outage model is future work."
        ),
        as_happened_summary=(
            "Tallinn's district heating is CHP-fed; a compounding electrical loss during a cold "
            "snap would take circulation pumps down with the grid, per docs/PLAN.md §6.2."
        ),
        current_practice_baseline="tallinn_line_rotation",
        build=chp_loss,
        proxy=True,
    ),
}


def list_presets() -> list[LibraryPreset]:
    return list(PRESETS.values())


def get_preset(preset_id: str) -> LibraryPreset:
    try:
        return PRESETS[preset_id]
    except KeyError as exc:
        raise KeyError(
            f"Unknown scenario preset '{preset_id}'; known presets: {sorted(PRESETS)}"
        ) from exc
