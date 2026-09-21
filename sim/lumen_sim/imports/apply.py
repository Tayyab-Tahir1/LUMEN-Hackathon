"""Applies a city's bring-your-data overlay (`sim/data/<city>/overlay/*.json`, written by
`imports.merge.merge_rows`) on top of its committed OSM baseline (S8 pilot fix round 1 Phase B item
14): until this module, an uploaded CSV was validated, merged, and written to disk, but nothing on
the run path ever read it back -- every run still used the untouched OSM baseline regardless of what
a city had imported.

Two halves, because gensets live outside `City` entirely (`DerFleet` is built separately, from the
city's own sites, by `scenarios.assets.build_der_fleet`):

- `load_city_with_overlay`: `critical_sites` (add a new site, or retier/enrich an existing one
  matched by `osm_id`) and `outage_groups` (override `Cell.group_id`) apply directly to `City`.
- `apply_der_overlay`: `gensets` rows apply to an already-built `DerFleet` (new `Genset`s, wired
  into `host_site_ids` the same explicit way `synth_fleet`'s own hospital/resilience-centre gensets
  are, just without relying on its `genset-<site id>` naming convention). `chargers` rows become new
  `Site`s only (`kind="charger"`) -- exactly like an OSM-derived charger POI already is; neither is
  wired into the EV/`EVCluster` fleet today (`scenarios/assets.py` builds that from per-cell
  synthesized clusters, not from charger sites), so an overlay charger keeps the same honest scope
  the baseline pipeline already has, not a new limitation this module introduces.

A row referencing an id that no longer resolves against this city (e.g. the critical-site row a
genset's `site_id` pointed at was itself later removed from a re-import) is skipped, not raised --
`imports.validate`/`imports.merge` already surface `unmatched` at import time; a stale reference
showing up later at run time is not a new error to surface, just a row this overlay can no longer
place.

New sites are assigned to their nearest cell by centroid lat/lon distance -- an approximation (not
the exact polygon-containment `data.partition.assign_points_to_cells` uses at pack-build time), fine
at city-cell scale and avoids pulling geopandas/shapely onto the run's hot path for a handful of
imported rows.
"""

from __future__ import annotations

import json

from lumen_sim.data.loaders import load_city
from lumen_sim.domain import Cell, City, Genset, Site, Tier
from lumen_sim.imports.merge import overlay_dir
from lumen_sim.scenarios.assets import DerFleet

OVERLAY_KINDS = ("critical_sites", "gensets", "chargers", "outage_groups")


def _read_overlay(city_id: str, kind: str) -> list[dict]:
    path = overlay_dir(city_id) / f"{kind}.json"
    return json.loads(path.read_text()) if path.exists() else []


def overlay_summary(city_id: str) -> dict[str, int]:
    """Row counts per overlay kind -- attached to a `Run` at creation time so `GET /runs/{id}` can
    show what imported data (if any) shaped this run, without replaying the full added/retiered/
    unmatched diff `imports.merge.merge_rows` already returned at upload time."""
    return {kind: len(_read_overlay(city_id, kind)) for kind in OVERLAY_KINDS}


def _nearest_cell_id(city: City, lat: float, lon: float) -> str:
    if not city.cells:
        raise ValueError("cannot place an imported site: city has no cells")
    return min(city.cells, key=lambda c: (c.centroid_lat - lat) ** 2 + (c.centroid_lon - lon) ** 2).id


def _apply_critical_sites(city: City, rows: list[dict]) -> City:
    # S8 pilot fix round 2 item 12: `sites_by_id` is the single source of truth, updated in place
    # per row and materialised into the new `City.sites` tuple once at the end -- the previous
    # version rebuilt a full `[... for s in sites]` list comprehension on every row (O(rows x sites)
    # for a batch of retier-only rows against a large pack).
    sites_by_id = {s.id: s for s in city.sites}
    order = [s.id for s in city.sites]
    for row in rows:
        existing = sites_by_id.get(row.get("osm_id")) if row.get("osm_id") else None
        if existing is not None:
            updated = existing.model_copy(
                update={
                    # `.get` (not `row["tier"]`/`row["kind"]`): an overlay file read back from disk
                    # is a plain dict, not re-validated against `CriticalSiteRow` -- a retier-only
                    # row missing one of these falls back to the existing site's own value instead
                    # of a `KeyError` crashing every run that reads this city's overlay.
                    "tier": Tier(row["tier"]) if row.get("tier") else existing.tier,
                    "kind": row.get("kind") or existing.kind,
                    "floor_area_m2": row.get("floor_area_m2") or existing.floor_area_m2,
                    "backup_genset_kw": row.get("backup_genset_kw") or existing.backup_genset_kw,
                    "backup_fuel_hours": row.get("backup_fuel_hours") or existing.backup_fuel_hours,
                }
            )
            sites_by_id[existing.id] = updated
        elif row.get("lat") is not None and row.get("lon") is not None:
            new_site = Site(
                id=row["id"], name=row["name"], tier=Tier(row["tier"]), kind=row["kind"],
                lat=row["lat"], lon=row["lon"], cell_id=_nearest_cell_id(city, row["lat"], row["lon"]),
                floor_area_m2=row.get("floor_area_m2"), backup_genset_kw=row.get("backup_genset_kw"),
                backup_fuel_hours=row.get("backup_fuel_hours"),
            )
            sites_by_id[new_site.id] = new_site
            order.append(new_site.id)
        # else: `osm_id` referenced no site in this pack and there is no lat/lon fallback --
        # `imports.validate` already required one of the two, so this only happens for a row
        # imported against a different city pack than the one being run now; skip it.
    return city.model_copy(update={"sites": tuple(sites_by_id[sid] for sid in order)})


def _apply_chargers(city: City, rows: list[dict]) -> City:
    sites_by_id = {s.id: s for s in city.sites}
    sites = list(city.sites)
    for row in rows:
        existing = sites_by_id.get(row.get("osm_id")) if row.get("osm_id") else None
        if existing is not None:
            continue  # a charger row retiers nothing today; osm_id here only ever meant "at this site"
        if row.get("lat") is not None and row.get("lon") is not None:
            sites.append(
                Site(
                    id=row["id"], name=row["name"], tier=Tier.T4, kind="charger",
                    lat=row["lat"], lon=row["lon"], cell_id=_nearest_cell_id(city, row["lat"], row["lon"]),
                )
            )
    return city.model_copy(update={"sites": tuple(sites)})


def _apply_outage_groups(city: City, rows: list[dict]) -> City:
    overrides = {row["cell_id"]: row["group_id"] for row in rows if row.get("cell_id")}
    if not overrides:
        return city
    cells: list[Cell] = [
        c.model_copy(update={"group_id": overrides[c.id]}) if c.id in overrides else c for c in city.cells
    ]
    return city.model_copy(update={"cells": tuple(cells)})


def load_city_with_overlay(city_id: str) -> City:
    """`load_city(city_id)` plus this city's `critical_sites`/`outage_groups` overlays, if any.
    Returns the untouched baseline when neither overlay exists -- the common case today."""
    city = load_city(city_id)
    critical_sites_rows = _read_overlay(city_id, "critical_sites")
    chargers_rows = _read_overlay(city_id, "chargers")
    outage_groups_rows = _read_overlay(city_id, "outage_groups")
    if not (critical_sites_rows or chargers_rows or outage_groups_rows):
        return city
    if critical_sites_rows:
        city = _apply_critical_sites(city, critical_sites_rows)
    if chargers_rows:
        city = _apply_chargers(city, chargers_rows)
    if outage_groups_rows:
        city = _apply_outage_groups(city, outage_groups_rows)
    return city


def apply_der_overlay(city_id: str, city: City, fleet: DerFleet) -> DerFleet:
    """Adds this city's `gensets` overlay rows to `fleet` -- `city` must already reflect this same
    city's `critical_sites` overlay (i.e. come from `load_city_with_overlay`), so a genset row can
    reference a site added by that same import batch, not only a pre-existing baseline site."""
    rows = _read_overlay(city_id, "gensets")
    if not rows:
        return fleet
    site_by_id = {s.id: s for s in city.sites}
    new_gensets: list[Genset] = []
    host_site_ids = dict(fleet.host_site_ids)
    for row in rows:
        site = site_by_id.get(row.get("site_id"))
        if site is None:
            continue  # referenced site no longer exists in this city pack -- see module docstring
        genset_id = f"overlay-genset-{row['id']}"
        new_gensets.append(
            Genset(
                id=genset_id, cell_id=site.cell_id, kw=row["kw"], fuel_hours=row["fuel_hours"],
                min_load_frac=row.get("min_load_frac", 0.3),
            )
        )
        host_site_ids[genset_id] = site.id
    if not new_gensets:
        return fleet
    return DerFleet(
        gensets=fleet.gensets + tuple(new_gensets), ev_clusters=fleet.ev_clusters,
        batteries=fleet.batteries, host_site_ids=host_site_ids,
    )
