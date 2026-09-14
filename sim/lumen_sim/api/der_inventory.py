"""DER inventory for a city's twin (`GET /cities/{id}/ders`): flattens the scenario's static
`DerFleet` (EV clusters, batteries, gensets -- see `scenarios.assets.build_der_fleet`) into one row
shape per asset, plus per-fleet-type and per-kind totals. Framework-free (no FastAPI import) so it
is unit-testable without an HTTP client, matching `api.runs`'s split.

Run-invariant: built fresh from a scenario id's fleet (`api.registry.build_context`), not from any
particular run's live state, so the same scenario id always returns the same inventory regardless
of whether a run exists for it. `DEFAULT_SCENARIO_ID` is the cold-snap preset -- the same fleet the
Tallinn twin's runs use by default (`registry._BASE_SCENARIOS["tallinn_coldsnap"]`).

No PV asset is synthesised anywhere in the engine today: `data.synth_fleet.build_pv_and_batteries`
is a documented S8 placeholder that always returns `()`, and `scenarios.assets.DerFleet` has no `pv`
field to source rows from. `ders` therefore has no `kind == "pv"` rows and
`summary.pv_capacity_kwp` is always `0.0` -- see docs/API.md.
"""

from __future__ import annotations

from lumen_sim.api.registry import ScenarioContext
from lumen_sim.api.schemas import (
    DerAssetRow,
    DerFleetTypeTotals,
    DerInventoryResponse,
    DerInventorySummary,
)
from lumen_sim.domain import Battery, EVCluster, Genset
from lumen_sim.engine.der_dynamics import v2g_pool_capacity_kwh

DEFAULT_SCENARIO_ID = "tallinn_coldsnap"


def _ev_cluster_row(cluster: EVCluster, site_id: str | None) -> DerAssetRow:
    return DerAssetRow(
        asset_id=cluster.id, cell_id=cluster.cell_id, kind="ev_cluster",
        fleet_type=cluster.fleet_type.value, n_vehicles=cluster.n_vehicles,
        capacity_kwh=cluster.capacity_kwh_total, v2g_share=cluster.v2g_share,
        v2g_pool_kwh=v2g_pool_capacity_kwh(cluster),
        charger_kw=cluster.p_charge_kw_total / cluster.n_vehicles if cluster.n_vehicles else None,
        power_kw=cluster.p_discharge_kw_total, site_id=site_id,
    )


def _battery_row(battery: Battery, site_id: str | None) -> DerAssetRow:
    return DerAssetRow(
        asset_id=battery.id, cell_id=battery.cell_id, kind="battery",
        capacity_kwh=battery.capacity_kwh, power_kw=battery.p_discharge_kw, site_id=site_id,
    )


def _genset_row(genset: Genset, site_id: str | None) -> DerAssetRow:
    return DerAssetRow(
        asset_id=genset.id, cell_id=genset.cell_id, kind="genset",
        power_kw=genset.kw, fuel_hours=genset.fuel_hours, site_id=site_id,
    )


def _fleet_type_totals(ev_clusters: tuple[EVCluster, ...]) -> list[DerFleetTypeTotals]:
    totals: dict[str, DerFleetTypeTotals] = {}
    for cluster in ev_clusters:
        key = cluster.fleet_type.value
        prior = totals.get(key)
        n_vehicles = cluster.n_vehicles + (prior.n_vehicles if prior else 0)
        capacity_kwh = cluster.capacity_kwh_total + (prior.capacity_kwh if prior else 0.0)
        power_kw = cluster.p_discharge_kw_total + (prior.power_kw if prior else 0.0)
        totals[key] = DerFleetTypeTotals(
            fleet_type=key, n_vehicles=n_vehicles, capacity_kwh=capacity_kwh, power_kw=power_kw,
        )
    return [totals[key] for key in sorted(totals)]


def build_der_inventory(city_id: str, ctx: ScenarioContext) -> DerInventoryResponse:
    fleet = ctx.fleet
    site_id_by_asset = fleet.host_site_ids
    rows = [
        *(_ev_cluster_row(c, site_id_by_asset.get(c.id)) for c in fleet.ev_clusters),
        *(_battery_row(b, site_id_by_asset.get(b.id)) for b in fleet.batteries),
        *(_genset_row(g, site_id_by_asset.get(g.id)) for g in fleet.gensets),
    ]
    summary = DerInventorySummary(
        by_fleet_type=_fleet_type_totals(fleet.ev_clusters),
        battery_capacity_kwh=sum(b.capacity_kwh for b in fleet.batteries),
        battery_power_kw=sum(b.p_discharge_kw for b in fleet.batteries),
        genset_power_kw=sum(g.kw for g in fleet.gensets),
        genset_count=len(fleet.gensets),
        pv_capacity_kwp=0.0,
    )
    return DerInventoryResponse(city_id=city_id, scenario_id=ctx.scenario_id, ders=rows, summary=summary)
