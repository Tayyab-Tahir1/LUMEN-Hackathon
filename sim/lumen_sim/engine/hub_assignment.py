"""Mobile hub assignment (docs/API.md "Mobile hub assignment", docs/PLAN.md §6.6 "Mobile
dispatch"): resilience hubs (T1 shelters + T0-D resilience centres with a synthetic V2G-charger
flag) and volunteer EVs (real `volunteer_ev` check-ins plus a small synthetic per-cell pool)
greedily assigned by distance and SoC, with a travel-energy cost deducted.

These volunteers are a lightweight, per-vehicle layer built specifically for this assignment --
distinct from `domain.EVCluster`, the aggregated per-cell fleet the dispatch MILP actually sees
(`domain/ders.py`: "the MILP dispatches clusters, not individual vehicles"). Nothing here feeds
the MILP unless `optim.controller.MilpController.use_hub_volunteers` is explicitly opted in
(docs/API.md).
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass

from lumen_sim.domain import SHELTER_KINDS, City, EVCluster, FleetType, Tier
from lumen_sim.powerflow.network import haversine_km

# Documented demo assumptions (no real charger-installation or volunteer-fleet registry exists):
V2G_CAPABLE_HUB_SHARE = 0.25  # fraction of resilience hubs assumed to carry a V2G-capable charger
CHARGERS_PER_HUB = 4  # simultaneous vehicles a V2G-capable hub can charge/discharge
SYNTHETIC_VOLUNTEERS_PER_CELL = 1  # synthetic volunteer EVs seeded per populated cell
TRAVEL_KWH_PER_KM = 0.2  # illustrative EV consumption for the travel-SoC cost
RESERVE_SOC_FLOOR_PCT = 20.0  # a vehicle never discharges below this SoC floor
DEFAULT_VOLUNTEER_BATTERY_KWH = 60.0  # used for a check-in that gives no `car_kwh`
VOLUNTEER_DISCHARGE_KW = 7.0  # a typical AC V2G-capable home charger's discharge rating
SYNTHETIC_SOC_MIN_PCT = 40.0
SYNTHETIC_SOC_MAX_PCT = 90.0
_QUEUE_LIMIT = 10

_HUB_KINDS_BY_TIER: dict[Tier, frozenset[str]] = {
    Tier.T1: SHELTER_KINDS,
    Tier.T0D: frozenset({"resilience_centre"}),
}


def _stable_fraction(key: str) -> float:
    """Deterministic, process-independent `[0, 1)` fraction for `key` (same rationale as
    `api.personas._stable_index`: Python's salted `hash()` would vary per process)."""
    digest = hashlib.sha256(key.encode()).digest()
    return int.from_bytes(digest[:8], "big") / 2**64


@dataclass(frozen=True)
class ResilienceHub:
    hub_id: str
    site_id: str
    name: str
    cell_id: str
    tier: str
    v2g_capable: bool
    chargers: int
    lat: float
    lon: float


@dataclass(frozen=True)
class VolunteerVehicle:
    vehicle_id: str
    cell_id: str
    lat: float
    lon: float
    battery_kwh: float
    soc_pct: float
    source: str  # "checkin" | "synthetic"


@dataclass(frozen=True)
class HubVehicleAssignment:
    vehicle_id: str
    source: str
    distance_km: float
    soc_arrival_pct: float
    kw_committed: float
    kwh_committed: float


@dataclass(frozen=True)
class HubAssignmentResult:
    hub: ResilienceHub
    powered: bool
    assigned: list[HubVehicleAssignment]
    queue: list[tuple[str, float]]
    kw_committed: float
    kwh_committed: float


def resilience_hubs(city: City) -> tuple[ResilienceHub, ...]:
    """Every T1 `shelter`-kind site and T0-D `resilience_centre`-kind site, each flagged
    `v2g_capable` by a documented synthetic share, deterministic per site id."""
    hubs = []
    for site in city.sites:
        if site.kind not in _HUB_KINDS_BY_TIER.get(site.tier, frozenset()):
            continue
        v2g_capable = _stable_fraction(f"{site.id}-v2g-hub") < V2G_CAPABLE_HUB_SHARE
        hubs.append(
            ResilienceHub(
                hub_id=f"hub-{site.id}", site_id=site.id, name=site.name, cell_id=site.cell_id,
                tier=site.tier.value, v2g_capable=v2g_capable,
                chargers=CHARGERS_PER_HUB if v2g_capable else 0, lat=site.lat, lon=site.lon,
            )
        )
    return tuple(sorted(hubs, key=lambda h: h.hub_id))


def synthetic_volunteer_pool(
    city: City, *, per_cell: int = SYNTHETIC_VOLUNTEERS_PER_CELL
) -> tuple[VolunteerVehicle, ...]:
    """A small deterministic per-cell volunteer pool, seeded only in populated cells (no real
    volunteer-EV registry exists -- see the module docstring)."""
    vehicles = []
    for cell in sorted(city.cells, key=lambda c: c.id):
        if cell.population_estimate <= 0:
            continue
        for i in range(per_cell):
            key = f"{cell.id}-volunteer-{i}"
            soc = SYNTHETIC_SOC_MIN_PCT + _stable_fraction(key) * (
                SYNTHETIC_SOC_MAX_PCT - SYNTHETIC_SOC_MIN_PCT
            )
            vehicles.append(
                VolunteerVehicle(
                    vehicle_id=f"synthetic-volunteer-{cell.id}-{i}", cell_id=cell.id,
                    lat=cell.centroid_lat, lon=cell.centroid_lon,
                    battery_kwh=DEFAULT_VOLUNTEER_BATTERY_KWH, soc_pct=round(soc, 1), source="synthetic",
                )
            )
    return tuple(vehicles)


def assign_hubs(
    hubs: Sequence[ResilienceHub],
    volunteers: Sequence[VolunteerVehicle],
    powered_hub_ids: frozenset[str],
) -> list[HubAssignmentResult]:
    """Greedy per-hub assignment (hub id order, so results are deterministic): a `v2g_capable`
    hub draws the nearest available candidates first, skipping any whose SoC can't cover the
    travel-energy cost plus the reserve floor, until its `chargers` count is full. A vehicle
    assigned to one hub is removed from the pool before the next hub is considered -- no vehicle
    is ever double-committed. A non-`v2g_capable` hub (or one with zero chargers) gets nothing:
    it cannot draw vehicle power at all.

    `powered_hub_ids` is keyed by `hub.hub_id`, not `cell_id` -- two hub sites (a shelter and a
    resilience centre) can share one cell with different power states, so "powered" must be a
    per-hub fact the caller already resolved, not re-derived here from a cell-level set."""
    remaining = list(volunteers)
    results: list[HubAssignmentResult] = []

    for hub in sorted(hubs, key=lambda h: h.hub_id):
        powered = hub.hub_id in powered_hub_ids
        if not hub.v2g_capable or hub.chargers <= 0:
            results.append(
                HubAssignmentResult(
                    hub=hub, powered=powered, assigned=[], queue=[], kw_committed=0.0, kwh_committed=0.0,
                )
            )
            continue

        candidates = sorted(
            ((haversine_km(hub.lat, hub.lon, v.lat, v.lon), v) for v in remaining),
            key=lambda pair: pair[0],
        )
        assigned: list[HubVehicleAssignment] = []
        used_ids: set[str] = set()
        for distance_km, vehicle in candidates:
            if len(assigned) >= hub.chargers:
                break
            travel_cost_pct = (distance_km * TRAVEL_KWH_PER_KM / vehicle.battery_kwh) * 100.0
            soc_arrival = vehicle.soc_pct - travel_cost_pct
            if soc_arrival <= RESERVE_SOC_FLOOR_PCT:
                continue
            deliverable_kwh = vehicle.battery_kwh * (soc_arrival - RESERVE_SOC_FLOOR_PCT) / 100.0
            assigned.append(
                HubVehicleAssignment(
                    vehicle_id=vehicle.vehicle_id, source=vehicle.source, distance_km=round(distance_km, 2),
                    soc_arrival_pct=round(soc_arrival, 1), kw_committed=VOLUNTEER_DISCHARGE_KW,
                    kwh_committed=round(deliverable_kwh, 2),
                )
            )
            used_ids.add(vehicle.vehicle_id)

        queue = [
            (vehicle.vehicle_id, round(distance_km, 2))
            for distance_km, vehicle in candidates
            if vehicle.vehicle_id not in used_ids
        ][:_QUEUE_LIMIT]
        remaining = [v for v in remaining if v.vehicle_id not in used_ids]
        results.append(
            HubAssignmentResult(
                hub=hub, powered=powered, assigned=assigned, queue=queue,
                kw_committed=sum(a.kw_committed for a in assigned),
                kwh_committed=round(sum(a.kwh_committed for a in assigned), 2),
            )
        )
    return results


def extra_hub_ev_clusters(city: City) -> tuple[EVCluster, ...]:
    """S8 MILP hook (docs/API.md "Mobile hub assignment", `optim.controller.MilpController.
    use_hub_volunteers`, off by default): one small extra `EVCluster` per V2G-capable hub that
    actually got an assignment, sized from that hub's greedy assignment against the **synthetic**
    volunteer pool only -- a real check-in is run-time state that doesn't exist yet when a
    `MilpController` is constructed, so this is necessarily a static, run-invariant approximation,
    the same "run-invariant twin fact" scope `api.der_inventory` already documents. Additive
    capacity the MILP may dispatch like any other cluster (tier-weighted against its objective) --
    never forced, and it changes no other cluster's constraints."""
    hubs = resilience_hubs(city)
    volunteers = synthetic_volunteer_pool(city)
    volunteers_by_id = {v.vehicle_id: v for v in volunteers}
    results = assign_hubs(hubs, volunteers, powered_hub_ids=frozenset())

    clusters = []
    for result in results:
        if not result.assigned:
            continue
        assigned_vehicles = [volunteers_by_id[a.vehicle_id] for a in result.assigned]
        soc_mean = sum(a.soc_arrival_pct for a in result.assigned) / len(result.assigned) / 100.0
        clusters.append(
            EVCluster(
                id=f"hub-volunteers-{result.hub.hub_id}", cell_id=result.hub.cell_id,
                fleet_type=FleetType.private, n_vehicles=len(assigned_vehicles),
                capacity_kwh_total=sum(v.battery_kwh for v in assigned_vehicles),
                p_charge_kw_total=0.0,  # volunteers only discharge at a hub, never charge from it
                p_discharge_kw_total=len(assigned_vehicles) * VOLUNTEER_DISCHARGE_KW,
                v2g_share=1.0, soc_mean=soc_mean, reserve_soc_mean=RESERVE_SOC_FLOOR_PCT / 100.0,
                # Already physically parked at the hub in this static approximation -- available
                # every hour, unlike a commute-pattern private cluster.
                availability_by_hour=tuple(1.0 for _ in range(24)),
            )
        )
    return tuple(clusters)
