"""Shared scenario wiring: synthetic assets, DER fleet, and the controllers under comparison.

`run_coldsnap` (S2's baseline-only DoD script) and `run_compare` (S3's baselines-vs-Lumen run) need
exactly the same city augmentation and DER fleet, so it lives here rather than being duplicated or
imported across scripts.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from lumen_sim.data.partition import GROUP_IDS
from lumen_sim.data.synth_fleet import (
    build_city_fleet_clusters,
    build_hospital_gensets,
    build_private_ev_clusters,
    build_resilience_centre_gensets,
    build_synthetic_t0d_sites,
    build_t0d_backup_batteries,
)
from lumen_sim.data.synth_loads import cell_demand_kw
from lumen_sim.domain import Battery, City, EVCluster, Genset, Tier
from lumen_sim.engine.baselines import Controller, LvivGroupsDiesel, TallinnLineRotation, ValenciaGensetsOnly
from lumen_sim.engine.scheduler import RotatingScheduler
from lumen_sim.optim.controller import MilpController
from lumen_sim.optim.heuristic import HeuristicFallback

# C2: Elektrilevi retains only a fraction of pre-crisis peak import capacity during the coldsnap
# event -- the rest is the deficit `TallinnLineRotation` must rotate-shed. Not given by the brief;
# a documented assumption (see docs/DATA.md) so the rotation logic has something real to do.
TALLINN_AVAILABLE_IMPORT_FRACTION = 0.6


@dataclass(frozen=True)
class DerFleet:
    """Every dispatchable asset a scenario run puts on the `Stepper`."""

    gensets: tuple[Genset, ...]
    ev_clusters: tuple[EVCluster, ...]
    batteries: tuple[Battery, ...]
    # genset/battery id -> the site it is wired to (site-local islanding, docs/ENGINE.md)
    host_site_ids: dict[str, str] = field(default_factory=dict)


def augment_with_synthetic_assets(city: City) -> City:
    """Adds synthetic T0-D sites (sirens/ESTER radio/resilience centres) to the run's site list."""
    return city.model_copy(update={"sites": tuple(city.sites) + build_synthetic_t0d_sites(city)})


def critical_cell_ids(city: City) -> frozenset[str]:
    return frozenset(s.cell_id for s in city.sites if s.tier in (Tier.T0, Tier.T0D))


def citywide_demand_kw(city: City, temp_c: float) -> float:
    """Total city demand at a fixed temperature and a fixed midday reference hour."""
    sites_by_cell: dict[str, list] = {}
    for site in city.sites:
        sites_by_cell.setdefault(site.cell_id, []).append(site)
    reference_time = datetime(2026, 1, 15, 12, 0)
    return sum(
        d.total_kw
        for cell in city.cells
        for d in cell_demand_kw(
            cell, sites_by_cell.get(cell.id, ()), reference_time, temp_c, city.id
        ).values()
    )


def build_der_fleet(city: City, coldest_temp_c: float) -> DerFleet:
    """Hospital + resilience-centre gensets, private and municipal EV clusters, and the T0-D
    siren/ESTER backup packs (M4). Every controller in a comparison sees the same fleet; what
    differs is how much of it each one is willing or able to use."""
    gensets = build_hospital_gensets(city, coldest_temp_c) + build_resilience_centre_gensets(
        city, coldest_temp_c
    )
    batteries = build_t0d_backup_batteries(city, coldest_temp_c)
    return DerFleet(
        gensets=gensets,
        ev_clusters=build_private_ev_clusters(city) + build_city_fleet_clusters(city),
        batteries=batteries,
        host_site_ids=host_site_ids(city, tuple(g.id for g in gensets) + tuple(b.id for b in batteries)),
    )


# `synth_fleet` names a site's genset `genset-<site id>` and its backup pack `backup-<site id>`.
_HOSTED_ASSET_PREFIXES = ("genset-", "backup-")


def host_site_ids(city: City, asset_ids: tuple[str, ...]) -> dict[str, str]:
    """Asset id -> host site id, from `synth_fleet`'s naming convention; unmatched ids are left out."""
    site_ids = {site.id for site in city.sites}
    hosts: dict[str, str] = {}
    for asset_id in asset_ids:
        for prefix in _HOSTED_ASSET_PREFIXES:
            site_id = asset_id.removeprefix(prefix)
            if asset_id.startswith(prefix) and site_id in site_ids:
                hosts[asset_id] = site_id
    return hosts


def build_baselines(city: City, fleet: DerFleet) -> dict[str, Controller]:
    """The three current-practice controllers, each scoped via `genset_ids` to the assets it is
    allowed to command (M1: Valencia commands hospital gensets only, matching its real scope)."""
    hospital_ids = frozenset(g.id for g in build_hospital_gensets(city, 0.0))
    all_genset_ids = frozenset(g.id for g in fleet.gensets)
    scheduler = RotatingScheduler(group_ids=GROUP_IDS, n_groups_off=2, block_ticks=8)
    return {
        "tallinn_line_rotation": TallinnLineRotation(critical_cell_ids=critical_cell_ids(city)),
        "valencia_gensets_only": ValenciaGensetsOnly(genset_ids=hospital_ids),
        "lviv_groups_diesel": LvivGroupsDiesel(
            scheduler=scheduler,
            cell_group_id={c.id: c.group_id for c in city.cells},
            genset_ids=all_genset_ids,
        ),
    }


def build_milp_controller(
    city: City,
    fleet: DerFleet,
    start: datetime,
    horizon_ticks: int = 96,
    time_limit_s: float = 2.0,
    coarse_tick_span: int = 8,
    grid_connected_der: bool = False,
) -> MilpController:
    """The Lumen controller: same city, same fleet, a 24-hour rolling horizon by default.

    `coarse_tick_span` sets the tail block length in native ticks; a 72-hour horizon uses 24
    (6-hour blocks) to stay inside the solve budget -- see docs/MODEL.md section 6.
    `grid_connected_der` (S9, off by default) lets DER relieve a city-wide import cap while every
    cell stays energised; gensets then run grid-parallel only behind their host site's meter.
    """
    return MilpController(
        city=city,
        gensets=fleet.gensets,
        ev_clusters=fleet.ev_clusters,
        batteries=fleet.batteries,
        start=start,
        horizon_ticks=horizon_ticks,
        time_limit_s=time_limit_s,
        coarse_tick_span=coarse_tick_span,
        fallback=HeuristicFallback(),
        grid_connected_der=grid_connected_der,
        genset_host_site_ids=dict(fleet.host_site_ids) if grid_connected_der else {},
    )
