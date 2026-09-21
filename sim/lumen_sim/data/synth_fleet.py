"""Synthetic EV fleet, hospital gensets, and defensive-tier (T0-D) node placement.

The Tallinn snapshot has no EV/battery/genset assets and is missing the civil-protection nodes
that are not systematically tagged in OSM (see docs/DATA.md "Known gaps"). This module derives
all of them deterministically from the committed city snapshot so a re-run reproduces the same
fleet and node placement.
"""

from __future__ import annotations

import math

from lumen_sim.data.synth_loads import site_essential_peak_kw
from lumen_sim.domain import PV, Battery, City, EVCluster, FleetType, Genset, Site, Tier

# --- Private EV fleet -------------------------------------------------------------------------
TALLINN_EV_PER_CAPITA = 1.0 / 45.0
PRIVATE_V2G_SHARE = 0.15
PRIVATE_EV_KWH_MEAN = 60.0
PRIVATE_CHARGER_KW = 11.0
PRIVATE_SOC_MEAN = 0.6
PRIVATE_RESERVE_SOC_MEAN = 0.3
# night (plugged in at home) vs daytime (commuting) plug-in fraction.
PRIVATE_AVAILABILITY_BY_HOUR: tuple[float, ...] = tuple(
    0.85 if (hour >= 22 or hour < 6) else 0.35 for hour in range(24)
)

# --- City fleet assets (M5: V2G-capable, per the brief's per-fleet-type discharge params) ------
BUS_FLEET_SIZE = 60
BUS_KWH = 350.0
BUS_KW = 150.0
BUS_V2G_SHARE = 1.0  # fully bidirectional
BUS_SOC_MEAN = 0.7
BUS_RESERVE_SOC_MEAN = 0.2
# depot-charging overnight, out on timetable through the service day.
BUS_AVAILABILITY_BY_HOUR: tuple[float, ...] = tuple(
    0.9 if hour < 5 else (0.5 if hour >= 23 else 0.1) for hour in range(24)
)

VAN_FLEET_SIZE = 40
VAN_KWH = 80.0
VAN_KW = 22.0  # not specified in the brief; documented assumption (workplace/depot AC charger).
VAN_V2G_SHARE = 1.0  # bidirectional at the charger's own rating
VAN_SOC_MEAN = 0.7
VAN_RESERVE_SOC_MEAN = 0.2
VAN_AVAILABILITY_BY_HOUR: tuple[float, ...] = tuple(
    0.9 if hour < 7 else (0.7 if hour >= 18 else 0.15) for hour in range(24)
)

TAXI_FLEET_SIZE = 300
TAXI_KWH = 65.0
TAXI_KW = 11.0  # documented assumption, matching private AC charger power.
TAXI_V2G_SHARE = 0.5  # brief: taxis bidirectional at half the fleet's charger rating
TAXI_SOC_MEAN = 0.6
TAXI_RESERVE_SOC_MEAN = 0.2
TAXI_CENTRAL_CELL_COUNT = 5
# inverse of the private curve: taxis are out working during the day, park/charge overnight less.
TAXI_AVAILABILITY_BY_HOUR: tuple[float, ...] = tuple(1.0 - a for a in PRIVATE_AVAILABILITY_BY_HOUR)

# --- Cold-weather usable-capacity factor ---------------------------------------------------
COLD_CAPACITY_MAX_DERATE = 0.30
COLD_CAPACITY_REFERENCE_SPAN_C = 25.0

# S8 pilot round 3 (docs/briefs/S8-pilot-scenarios.md item 3): a hot-weather counterpart to
# `cold_weather_capacity_factor` was considered for Valencia's `heatwave` preset (EV battery
# thermal-management systems do derate charge/discharge power in extreme heat) and deliberately
# NOT added -- this round's research found qualitative industry statements about heat derating but
# no quantified, sourceable curve comparable to the cold-derate figure above (which has a clear
# physical basis: lithium-ion internal resistance rising in the cold). Adding an invented number
# here would fail the brief's "source every number or mark it an assumption" bar in a way a
# documented omission does not -- see docs/DATA.md "EV hot-weather derate: not added".

# --- Hospital / resilience-centre gensets (F2: sized to essential peak demand, not floor area) --
GENSET_SIZING_FACTOR = 1.2  # sized to 1.2x the site's essential peak demand at the coldest hour
HOSPITAL_GENSET_MIN_LOAD_FRAC = 0.3
HOSPITAL_GENSET_FUEL_HOURS = 48.0
LARGEST_HOSPITAL_FUEL_HOURS = 72.0  # the two largest hospitals get a bigger fuel reserve
LARGEST_HOSPITAL_COUNT = 2
RESILIENCE_CENTRE_GENSET_FUEL_HOURS = 24.0

# --- Synthetic T0-D placement --------------------------------------------------------------
SIREN_CELLS_PER_SIREN = 3
SIREN_BACKUP_HOURS = 6.0
ESTER_RADIO_BACKUP_HOURS = 8.0


def cold_weather_capacity_factor(temp_c: float) -> float:
    """`f(T) = 1 - 0.30 * clamp((0 - T) / 25, 0, 1)` -- usable EV capacity in cold weather."""
    fraction_below_freezing = max(0.0, min(1.0, (0.0 - temp_c) / COLD_CAPACITY_REFERENCE_SPAN_C))
    return 1.0 - COLD_CAPACITY_MAX_DERATE * fraction_below_freezing


def build_private_ev_clusters(city: City) -> tuple[EVCluster, ...]:
    """One private-EV cluster per cell with population, sized from the Tallinn EV-per-capita rate."""
    clusters = []
    for cell in city.cells:
        n_vehicles = round(cell.population_estimate * TALLINN_EV_PER_CAPITA)
        if n_vehicles <= 0:
            continue
        clusters.append(
            EVCluster(
                id=f"ev-private-{cell.id}",
                cell_id=cell.id,
                fleet_type=FleetType.private,
                n_vehicles=n_vehicles,
                capacity_kwh_total=n_vehicles * PRIVATE_EV_KWH_MEAN,
                p_charge_kw_total=n_vehicles * PRIVATE_CHARGER_KW,
                p_discharge_kw_total=n_vehicles * PRIVATE_V2G_SHARE * PRIVATE_CHARGER_KW,
                v2g_share=PRIVATE_V2G_SHARE,
                soc_mean=PRIVATE_SOC_MEAN,
                reserve_soc_mean=PRIVATE_RESERVE_SOC_MEAN,
                availability_by_hour=PRIVATE_AVAILABILITY_BY_HOUR,
            )
        )
    return tuple(clusters)


def _pick_depot_cell_id(city: City) -> str:
    """Deterministic single-depot placement: the cell with the most industrial sites, tie-broken
    by population then id; falls back to the most populous cell if no industrial site exists.
    """
    industrial_count: dict[str, int] = {}
    for site in city.sites:
        if site.kind == "industrial":
            industrial_count[site.cell_id] = industrial_count.get(site.cell_id, 0) + 1
    if industrial_count:
        population_by_id = {c.id: c.population_estimate for c in city.cells}
        return max(
            industrial_count,
            key=lambda cid: (industrial_count[cid], population_by_id[cid], cid),
        )
    return max(city.cells, key=lambda c: (c.population_estimate, c.id)).id


def _central_cells(city: City, n: int) -> tuple[str, ...]:
    ranked = sorted(city.cells, key=lambda c: (-c.population_estimate, c.id))
    return tuple(c.id for c in ranked[:n])


def _split_evenly(total: int, n_parts: int) -> list[int]:
    """Splits `total` into `n_parts` whole-number shares that sum exactly to `total`."""
    base, remainder = divmod(total, n_parts)
    return [base + (1 if i < remainder else 0) for i in range(n_parts)]


def build_city_fleet_clusters(city: City) -> tuple[EVCluster, ...]:
    """City-owned fleet assets: one bus depot cluster, one van fleet cluster, and a taxi fleet
    spread across the most populous ("central") cells.
    """
    if not city.cells:
        return ()
    depot_cell_id = _pick_depot_cell_id(city)
    clusters = [
        EVCluster(
            id="ev-bus-depot",
            cell_id=depot_cell_id,
            fleet_type=FleetType.bus,
            n_vehicles=BUS_FLEET_SIZE,
            capacity_kwh_total=BUS_FLEET_SIZE * BUS_KWH,
            p_charge_kw_total=BUS_FLEET_SIZE * BUS_KW,
            p_discharge_kw_total=BUS_FLEET_SIZE * BUS_KW * BUS_V2G_SHARE,
            v2g_share=BUS_V2G_SHARE,
            soc_mean=BUS_SOC_MEAN,
            reserve_soc_mean=BUS_RESERVE_SOC_MEAN,
            availability_by_hour=BUS_AVAILABILITY_BY_HOUR,
        ),
        EVCluster(
            id="ev-van-fleet",
            cell_id=depot_cell_id,
            fleet_type=FleetType.van,
            n_vehicles=VAN_FLEET_SIZE,
            capacity_kwh_total=VAN_FLEET_SIZE * VAN_KWH,
            p_charge_kw_total=VAN_FLEET_SIZE * VAN_KW,
            p_discharge_kw_total=VAN_FLEET_SIZE * VAN_KW * VAN_V2G_SHARE,
            v2g_share=VAN_V2G_SHARE,
            soc_mean=VAN_SOC_MEAN,
            reserve_soc_mean=VAN_RESERVE_SOC_MEAN,
            availability_by_hour=VAN_AVAILABILITY_BY_HOUR,
        ),
    ]

    central_cells = _central_cells(city, min(TAXI_CENTRAL_CELL_COUNT, len(city.cells)))
    taxi_counts = _split_evenly(TAXI_FLEET_SIZE, len(central_cells))
    for cell_id, n_vehicles in zip(central_cells, taxi_counts, strict=True):
        if n_vehicles <= 0:
            continue
        clusters.append(
            EVCluster(
                id=f"ev-taxi-{cell_id}",
                cell_id=cell_id,
                fleet_type=FleetType.taxi,
                n_vehicles=n_vehicles,
                capacity_kwh_total=n_vehicles * TAXI_KWH,
                p_charge_kw_total=n_vehicles * TAXI_KW,
                p_discharge_kw_total=n_vehicles * TAXI_KW * TAXI_V2G_SHARE,
                v2g_share=TAXI_V2G_SHARE,
                soc_mean=TAXI_SOC_MEAN,
                reserve_soc_mean=TAXI_RESERVE_SOC_MEAN,
                availability_by_hour=TAXI_AVAILABILITY_BY_HOUR,
            )
        )
    return tuple(clusters)


def build_hospital_gensets(city: City, coldest_temp_c: float) -> tuple[Genset, ...]:
    """One backup genset per hospital site, sized to `GENSET_SIZING_FACTOR` x its essential peak
    demand at `coldest_temp_c` (the scenario's coldest hour). The two largest hospitals (by
    essential peak -- ties broken by site id, since this model gives every hospital the same
    floor-area estimate) get a 72h fuel reserve instead of 48h. Water infrastructure gets no
    genset at all (see docs/DATA.md -- a deliberate finding, not an oversight: Tallinn's water
    works commonly lack backup power).
    """
    hospitals = [s for s in city.sites if s.kind == "hospital"]
    peak_kw_by_id = {s.id: site_essential_peak_kw(s, city.id, coldest_temp_c) for s in hospitals}
    largest_ids = frozenset(
        s.id for s in sorted(hospitals, key=lambda s: (-peak_kw_by_id[s.id], s.id))[:LARGEST_HOSPITAL_COUNT]
    )
    return tuple(
        Genset(
            id=f"genset-{site.id}",
            cell_id=site.cell_id,
            kw=peak_kw_by_id[site.id] * GENSET_SIZING_FACTOR,
            fuel_hours=LARGEST_HOSPITAL_FUEL_HOURS if site.id in largest_ids else HOSPITAL_GENSET_FUEL_HOURS,
            min_load_frac=HOSPITAL_GENSET_MIN_LOAD_FRAC,
        )
        for site in hospitals
    )


def build_resilience_centre_gensets(city: City, coldest_temp_c: float) -> tuple[Genset, ...]:
    """One backup genset per synthetic resilience-centre site (see `build_synthetic_t0d_sites`),
    sized the same way as hospital gensets but with a 24h fuel reserve.
    """
    centres = [s for s in city.sites if s.kind == "resilience_centre"]
    return tuple(
        Genset(
            id=f"genset-{site.id}",
            cell_id=site.cell_id,
            kw=site_essential_peak_kw(site, city.id, coldest_temp_c) * GENSET_SIZING_FACTOR,
            fuel_hours=RESILIENCE_CENTRE_GENSET_FUEL_HOURS,
            min_load_frac=HOSPITAL_GENSET_MIN_LOAD_FRAC,
        )
        for site in centres
    )


def build_t0d_backup_batteries(city: City, coldest_temp_c: float) -> tuple[Battery, ...]:
    """M4: the battery each T0-D siren / ESTER radio node carries, as a `Battery` asset.

    EE-ALARM sirens and ESTER relays are not grid-independent -- they hold hours of battery, then
    go silent. Sizing the pack at (essential peak kW x the site's own `backup_fuel_hours`) and
    starting it full makes that depletion fall out of the Stepper's ordinary storage SoC
    integration rather than needing a separate timer: the pack carries its site through the first
    hours of a blackout and the T0-D survival clock starts when it runs flat, unless EV or genset
    capacity reaches the cell first. Sites with no `backup_fuel_hours` (resilience centres, which
    get a genset instead) are skipped.
    """
    batteries: list[Battery] = []
    for site in city.sites:
        if site.tier is not Tier.T0D or not site.backup_fuel_hours:
            continue
        peak_kw = site_essential_peak_kw(site, city.id, coldest_temp_c)
        if peak_kw <= 0:
            continue
        batteries.append(
            Battery(
                id=f"backup-{site.id}",
                cell_id=site.cell_id,
                capacity_kwh=peak_kw * site.backup_fuel_hours,
                p_charge_kw=peak_kw,
                p_discharge_kw=peak_kw,
                soc=1.0,
            )
        )
    return tuple(batteries)


def build_pv_and_batteries(city: City) -> tuple[tuple[PV, ...], tuple[Battery, ...]]:
    """No stationary PV/battery assets are synthesised from OSM data in S2 -- placeholder for
    S8 preset authoring, kept here so callers have one place to source every DER type.
    """
    return (), ()


def build_synthetic_t0d_sites(city: City) -> tuple[Site, ...]:
    """Places T0-D nodes the OSM pipeline cannot find: EE-ALARM sirens, ESTER radio relays, and
    resilience-centre flags on an existing school per district.
    """
    sites: list[Site] = []
    sorted_cells = sorted(city.cells, key=lambda c: c.id)

    n_sirens = math.ceil(len(sorted_cells) / SIREN_CELLS_PER_SIREN) if sorted_cells else 0
    for i in range(n_sirens):
        chunk = sorted_cells[i * SIREN_CELLS_PER_SIREN : (i + 1) * SIREN_CELLS_PER_SIREN]
        host_cell = max(chunk, key=lambda c: (c.population_estimate, c.id))
        sites.append(
            Site(
                id=f"synthetic-siren-{i}",
                name=f"EE-ALARM siren {i}",
                tier=Tier.T0D,
                kind="siren_synthetic",
                lat=host_cell.centroid_lat,
                lon=host_cell.centroid_lon,
                cell_id=host_cell.id,
                backup_fuel_hours=SIREN_BACKUP_HOURS,
            )
        )

    schools_by_cell: dict[str, Site] = {s.cell_id: s for s in city.sites if s.kind == "school"}
    for district in city.districts:
        district_cells = [c for c in sorted_cells if c.district_id == district.id]
        if not district_cells:
            continue
        radio_cell = max(district_cells, key=lambda c: (c.population_estimate, c.id))
        sites.append(
            Site(
                id=f"synthetic-ester-radio-{district.id}",
                name=f"ESTER radio relay -- {district.name}",
                tier=Tier.T0D,
                kind="ester_radio",
                lat=radio_cell.centroid_lat,
                lon=radio_cell.centroid_lon,
                cell_id=radio_cell.id,
                backup_fuel_hours=ESTER_RADIO_BACKUP_HOURS,
            )
        )

        flaggable_school = next(
            (schools_by_cell[c.id] for c in district_cells if c.id in schools_by_cell), None
        )
        if flaggable_school is not None:
            sites.append(
                Site(
                    id=f"synthetic-resilience-{flaggable_school.id}",
                    name=f"Resilience centre -- {flaggable_school.name}",
                    tier=Tier.T0D,
                    kind="resilience_centre",
                    lat=flaggable_school.lat,
                    lon=flaggable_school.lon,
                    cell_id=flaggable_school.cell_id,
                )
            )

    return tuple(sites)
