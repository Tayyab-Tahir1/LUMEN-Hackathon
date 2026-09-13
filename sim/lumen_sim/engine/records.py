"""Per-tick records for the API (S4 prerequisite P1): one JSON-serialisable `TickRecord` per tick.

`Stepper.run(..., on_tick=callback)` builds a record after each tick's dispatch, depletion and
charging, so SoC and fuel are *end-of-tick* values and consecutive records form a trajectory. Nothing
here carries tuple keys or enum keys: every mapping is flattened into rows, so `model_dump_json()`
is the wire format.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from lumen_sim.domain import Battery, EVCluster, Genset, Tier
from lumen_sim.engine.charger_fleet import ChargerFleet
from lumen_sim.engine.der_dynamics import v2g_pool_capacity_kwh
from lumen_sim.engine.dispatch import CellDispatchResult
from lumen_sim.engine.islands import DispatchIsland
from lumen_sim.engine.state import Actions


class CellTierRecord(BaseModel):
    cell_id: str
    tier: str
    essential_served_kw: float
    essential_shed_kw: float
    comfort_served_kw: float
    comfort_shed_kw: float


class IslandRecord(BaseModel):
    dark_cell_ids: list[str]
    transit_cell_ids: list[str]


class DerAssetRecord(BaseModel):
    """One asset at the end of the tick. Fields that do not apply to the asset kind are `None`."""

    asset_id: str
    cell_id: str
    kind: Literal["ev_cluster", "battery", "genset"]
    soc: float | None = None  # EV clusters: of the V2G pool
    fuel_kwh: float | None = None
    availability: float | None = None
    setpoint_kw: float | None = None  # signed storage setpoint as applied (negative = export)
    genset_on: bool | None = None
    genset_level_kw: float | None = None
    produced_kw: float = 0.0
    charged_kw: float = 0.0


class PlannedAppliedRecord(BaseModel):
    asset_id: str
    planned_kw: float
    applied_kw: float


class ChargerCommandRecord(BaseModel):
    charger_id: str
    cluster_id: str
    cell_id: str
    status: str
    connected: bool
    setpoint_kw: float


class AlertRecord(BaseModel):
    kind: str
    detail: str


class TickRecord(BaseModel):
    tick: int
    timestamp: datetime
    temperature_c: float
    energised_cell_ids: list[str]  # the hazard timeline's grid state, before controller cuts
    forced_off_cell_ids: list[str]
    tier_exempt: bool
    islanding_mode: Literal["site_local", "coordinated"] = "site_local"
    damaged_edges: list[list[str]]
    islands: list[IslandRecord]
    cells: list[CellTierRecord]
    der: list[DerAssetRecord]
    planned_vs_applied: list[PlannedAppliedRecord]
    charger_commands: list[ChargerCommandRecord]
    alerts: list[AlertRecord]
    import_cap_shed_kw: float
    risk: dict[str, float] = Field(default_factory=dict)  # placeholder for S4's risk scores
    activated_shelter_ids: list[str] = Field(default_factory=list)  # S4-fixes M4


def collect_ticks(run: Callable[[Callable[[TickRecord], None]], object]) -> list[TickRecord]:
    """Runs `run(on_tick)` and returns every record it emitted, e.g.
    `collect_ticks(lambda on_tick: stepper.run(controller, n, on_tick=on_tick))`."""
    records: list[TickRecord] = []
    run(records.append)
    return records


def build_tick_record(
    *,
    tick: int,
    timestamp: datetime,
    temperature_c: float,
    energised_cells: frozenset[str],
    damaged_edges: frozenset[frozenset[str]],
    islands: tuple[DispatchIsland, ...],
    results: dict[str, CellDispatchResult],
    actions: Actions,
    ev_clusters: tuple[EVCluster, ...],
    batteries: tuple[Battery, ...],
    gensets: tuple[Genset, ...],
    genset_on: dict[str, bool],
    setpoints_kw: dict[str, float],
    energy_kwh_by_storage_id: dict[str, float],
    fuel_kwh_by_genset_id: dict[str, float],
    produced_by_asset: dict[str, float],
    charged_kw_by_asset: dict[str, float],
    charger_fleets: tuple[ChargerFleet, ...],
    import_cap_shed_kw: float,
    risk: dict[str, float] | None = None,
    activated_shelter_ids: frozenset[str] | None = None,
) -> TickRecord:
    return TickRecord(
        tick=tick,
        timestamp=timestamp,
        temperature_c=temperature_c,
        energised_cell_ids=sorted(energised_cells),
        forced_off_cell_ids=sorted(actions.forced_off_cells),
        tier_exempt=actions.tier_exempt,
        islanding_mode=actions.islanding_mode,
        damaged_edges=sorted(sorted(edge) for edge in damaged_edges),
        islands=[
            IslandRecord(dark_cell_ids=sorted(i.dark), transit_cell_ids=sorted(i.transit))
            for i in islands
        ],
        cells=[
            CellTierRecord(
                cell_id=cell_id, tier=tier.value,
                essential_served_kw=d.essential_served_kw, essential_shed_kw=d.essential_shed_kw,
                comfort_served_kw=d.comfort_served_kw, comfort_shed_kw=d.comfort_shed_kw,
            )
            for cell_id, result in sorted(results.items())
            for tier in Tier
            for d in (result.dispatch_by_tier[tier],)
        ],
        der=_der_rows(
            timestamp.hour, ev_clusters, batteries, gensets, genset_on, actions, setpoints_kw,
            energy_kwh_by_storage_id, fuel_kwh_by_genset_id, produced_by_asset, charged_kw_by_asset,
        ),
        planned_vs_applied=[
            PlannedAppliedRecord(asset_id=asset_id, planned_kw=planned, applied_kw=applied)
            for asset_id, (planned, applied) in sorted(actions.planned_vs_applied.items())
        ],
        charger_commands=[
            ChargerCommandRecord(
                charger_id=c.id, cluster_id=fleet.cluster_id, cell_id=c.cell_id,
                status=c.status.value, connected=c.connected, setpoint_kw=c.setpoint_kw,
            )
            for fleet in charger_fleets
            for c in fleet.chargers
        ],
        alerts=[AlertRecord(kind=kind, detail=detail) for kind, detail in actions.alerts],
        import_cap_shed_kw=import_cap_shed_kw,
        risk=risk or {},
        activated_shelter_ids=sorted(activated_shelter_ids or ()),
    )


def _der_rows(
    hour, ev_clusters, batteries, gensets, genset_on, actions, setpoints_kw,
    energy_kwh_by_storage_id, fuel_kwh_by_genset_id, produced_by_asset, charged_kw_by_asset,
) -> list[DerAssetRecord]:
    rows = []
    for cluster in ev_clusters:
        pool_kwh = v2g_pool_capacity_kwh(cluster)
        rows.append(DerAssetRecord(
            asset_id=cluster.id, cell_id=cluster.cell_id, kind="ev_cluster",
            soc=energy_kwh_by_storage_id[cluster.id] / pool_kwh if pool_kwh > 0 else 0.0,
            availability=cluster.availability_by_hour[hour],
            setpoint_kw=setpoints_kw.get(cluster.id),
            produced_kw=produced_by_asset.get(cluster.id, 0.0),
            charged_kw=charged_kw_by_asset.get(cluster.id, 0.0),
        ))
    for battery in batteries:
        rows.append(DerAssetRecord(
            asset_id=battery.id, cell_id=battery.cell_id, kind="battery",
            soc=energy_kwh_by_storage_id[battery.id] / battery.capacity_kwh
            if battery.capacity_kwh > 0 else 0.0,
            setpoint_kw=setpoints_kw.get(battery.id),
            produced_kw=produced_by_asset.get(battery.id, 0.0),
            charged_kw=charged_kw_by_asset.get(battery.id, 0.0),
        ))
    for genset in gensets:
        rows.append(DerAssetRecord(
            asset_id=genset.id, cell_id=genset.cell_id, kind="genset",
            fuel_kwh=fuel_kwh_by_genset_id[genset.id],
            genset_on=genset_on.get(genset.id, False),
            genset_level_kw=actions.genset_level_kw.get(genset.id),
            produced_kw=produced_by_asset.get(genset.id, 0.0),
        ))
    return rows
