"""Per-tick records for the API (S4 prerequisite P1): one JSON-serialisable `TickRecord` per tick.

`Stepper.run(..., on_tick=callback)` builds a record after each tick's dispatch, depletion and
charging, so SoC and fuel are *end-of-tick* values and consecutive records form a trajectory. Nothing
here carries tuple keys or enum keys: every mapping is flattened into rows, so `model_dump_json()`
is the wire format.

`TickRecord.pv_kw` is always `0.0`: no PV asset kind is wired into the engine anywhere today --
`data.synth_fleet.build_pv_and_batteries` is a documented S8 placeholder that always returns `()`,
`domain.PV` is never added to a `DerFleet`, and `Stepper` carries no PV field to derive production
from. The field exists so the API shape doesn't have to change again once PV synthesis lands; see
docs/API.md.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from lumen_sim.domain import Battery, EVCluster, Genset, Tier
from lumen_sim.engine.charger_fleet import ChargerFleet
from lumen_sim.engine.der_dynamics import v2g_pool_capacity_kwh
from lumen_sim.engine.der_sources import DerKind, DerSource
from lumen_sim.engine.dispatch import CellDispatchResult
from lumen_sim.engine.islands import DispatchIsland, report_islands_by_district
from lumen_sim.engine.state import Actions

# Mirrors `tick_dispatch.GRID_FORMING_KINDS` (engine must not import the API layer back, and this
# is the only other module that needs the concept -- to pick each island's anchor asset for the
# record, see `_island_rows`). PV would join this set once/if the engine ever gains a PV DER kind.
_GRID_FORMING_KINDS = frozenset({DerKind.genset, DerKind.storage})


class CellTierRecord(BaseModel):
    cell_id: str
    tier: str
    essential_served_kw: float
    essential_shed_kw: float
    comfort_served_kw: float
    comfort_shed_kw: float


class IslandRecord(BaseModel):
    """One reported island (empty for site-local ticks -- see `TickDispatch.islands`'s docstring):
    one district's share of a `tick_dispatch`-computed `DispatchIsland`
    (`islands.report_islands_by_district` -- a raw feeder-graph component can legitimately span
    every district once enough of the city is dark at once; the console means "a district's cells
    behind one grid-forming anchor" by "island", not "one connected component", see docs/ENGINE.md).
    `anchor_*`/`grid_forming_kw` identify whatever actually sets that district slice's
    voltage/frequency reference this tick (`tick_dispatch.island_has_grid_former`'s same two
    cases, evaluated within the district):

    - A live transit cell ties the island back to the grid -- `anchor_cell_id` is that transit
      cell (lexicographically smallest, for determinism), `anchor_asset_id` is `None` (there is no
      single DER asset forming it) and `grid_forming_kw` is `0.0`. This transit cell may sit in a
      *different* district than this row's dark cells -- a district slice with no transit cell of
      its own can still be tied to the live grid through a neighbouring district's transit cell,
      since the min-cost flow that served it saw the whole (undivided) feeder-graph component,
      not this district's slice of it (S6 fix #12; see `anchor_district_id`).
    - Otherwise the highest-offered genset/storage source inside the island's dark cells forms it
      -- `anchor_cell_id`/`anchor_asset_id` are that asset's cell/id and `grid_forming_kw` is its
      offered kW this tick.
    - An unformed island (no transit tie, no committed grid-forming source -- everything inside it
      goes unserved) still gets a location: `anchor_cell_id` falls back to its lexicographically
      smallest dark cell, `anchor_asset_id` stays `None`, `grid_forming_kw` is `0.0`.

    `anchor_district_id` is simply the district containing whichever cell `anchor_cell_id` names --
    equal to this row's own district in every case except the cross-district transit-tie case above.
    """

    dark_cell_ids: list[str]
    transit_cell_ids: list[str]
    anchor_cell_id: str
    anchor_district_id: str
    anchor_asset_id: str | None = None
    grid_forming_kw: float = 0.0
    served_essential_kw: float = 0.0  # essential kW actually served across the island's dark cells
    essential_demand_kw: float = 0.0  # essential kW demanded across the island's dark cells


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
    grid_import_kw: float = 0.0  # sum of every cell's grid_kw this tick; 0.0 whenever the grid is down
    pv_kw: float = 0.0  # total PV output this tick -- always 0.0 today, see the module docstring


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
    cell_district_id: Mapping[str, str],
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
    sources: tuple[DerSource, ...] = (),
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
        islands=_island_rows(islands, results, sources, cell_district_id),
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
        grid_import_kw=sum(result.grid_kw for result in results.values()),
        pv_kw=0.0,  # no PV DER kind exists in the engine yet -- see the module docstring
    )


def _island_rows(
    islands: tuple[DispatchIsland, ...],
    results: dict[str, CellDispatchResult],
    sources: tuple[DerSource, ...],
    cell_district_id: Mapping[str, str],
) -> list[IslandRecord]:
    rows = []
    for island in report_islands_by_district(islands, cell_district_id):
        served_essential_kw = 0.0
        essential_demand_kw = 0.0
        for cell_id in island.dark:
            result = results.get(cell_id)
            if result is None:
                continue
            for tier_dispatch in result.dispatch_by_tier.values():
                served_essential_kw += tier_dispatch.essential_served_kw
                essential_demand_kw += tier_dispatch.essential_served_kw + tier_dispatch.essential_shed_kw

        grid_forming_sources = sorted(
            (
                s for s in sources
                if s.cell_id in island.dark and s.kind in _GRID_FORMING_KINDS and s.offered_kw > 0
            ),
            key=lambda s: (-s.offered_kw, s.asset_id),
        )
        if island.transit:
            # A local transit cell: this district slice ties back to the grid on its own.
            anchor_cell_id, anchor_asset_id, grid_forming_kw = min(island.transit), None, 0.0
        elif island.reach_transit:
            # No *local* transit cell, but the parent (undivided) island does reach the live grid --
            # through a neighbouring district's transit cell. The dispatch that served this slice
            # already saw that whole tie (S6 fix #12): report the real anchor even though it sits
            # outside this row's own district, rather than misreporting a local genset or "unformed".
            anchor_cell_id, anchor_asset_id, grid_forming_kw = min(island.reach_transit), None, 0.0
        elif grid_forming_sources:
            top = grid_forming_sources[0]
            anchor_cell_id, anchor_asset_id, grid_forming_kw = top.cell_id, top.asset_id, top.offered_kw
        else:
            anchor_cell_id, anchor_asset_id, grid_forming_kw = min(island.dark), None, 0.0
        anchor_district_id = cell_district_id.get(anchor_cell_id, anchor_cell_id)

        rows.append(IslandRecord(
            dark_cell_ids=sorted(island.dark), transit_cell_ids=sorted(island.transit),
            anchor_cell_id=anchor_cell_id, anchor_district_id=anchor_district_id,
            anchor_asset_id=anchor_asset_id,
            grid_forming_kw=grid_forming_kw, served_essential_kw=served_essential_kw,
            essential_demand_kw=essential_demand_kw,
        ))
    return rows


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
