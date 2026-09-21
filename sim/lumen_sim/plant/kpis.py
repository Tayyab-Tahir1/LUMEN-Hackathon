"""KPIs for a live session: the same numbers, from the same records (docs/LIVE.md §5).

`compute_kpis` wants a `ScenarioResult`, which only `Stepper.run` produces. A live session has no
`Stepper` to produce one -- but it has the `TickRecord`s, and every field of `ScenarioResult` is
recoverable from them, because the records are what the KPI layer reads anyway. This module does
that reconstruction, reusing `engine/kpi.RunTotals` (including both survival clocks and the
"material shortfall" rule) rather than re-deriving any of it.

`sim/tests/test_plant_kpis.py` pins the reconstruction against a real batch run's own
`ScenarioResult`, field for field -- so a live session's headline numbers are the batch path's
numbers, not a parallel definition of them.
"""

from __future__ import annotations

from collections.abc import Sequence

from lumen_sim.domain import Battery, EVCluster, Genset, Tier
from lumen_sim.engine.clock import TICK_HOURS
from lumen_sim.engine.dispatch import CellDispatchResult, TierDispatch
from lumen_sim.engine.kpi import RunTotals, survival_hours
from lumen_sim.engine.records import TickRecord
from lumen_sim.engine.stepper import ScenarioResult

__all__ = ["scenario_result_from_records"]


def scenario_result_from_records(
    records: Sequence[TickRecord],
    *,
    ev_clusters: tuple[EVCluster, ...],
    batteries: tuple[Battery, ...],
    gensets: tuple[Genset, ...],
    n_ticks: int | None = None,
) -> ScenarioResult:
    """Rebuilds a `ScenarioResult` from a session's own tick records."""
    totals = RunTotals.empty()
    fleet_type = {c.id: c.fleet_type for c in ev_clusters}
    storage_ids = {c.id for c in ev_clusters} | {b.id for b in batteries}
    fuel_start = {g.id: g.kw * g.fuel_hours for g in gensets}
    fuel_now = dict(fuel_start)
    max_island_cells = 0
    ticks_pooling = 0

    for record in records:
        totals.accumulate(_cell_results(record), record.tick)
        if record.import_cap_shed_kw > 0:
            totals.import_cap_shed_kwh += record.import_cap_shed_kw * TICK_HOURS
            totals.ticks_import_cap_enforced += 1
        island_cells = max((len(i.dark_cell_ids) for i in record.islands), default=0)
        max_island_cells = max(max_island_cells, island_cells)
        if island_cells >= 2:
            ticks_pooling += 1
        for asset in record.der:
            delivered_kwh = asset.produced_kw * TICK_HOURS
            if delivered_kwh > 0 and asset.asset_id in storage_ids:
                RunTotals.add(totals.produced_kwh_by_asset, asset.asset_id, delivered_kwh)
                kind = fleet_type.get(asset.asset_id)
                if kind is None:
                    totals.battery_discharged_kwh += delivered_kwh
                else:
                    totals.ev_discharged_kwh[kind] += delivered_kwh
            if asset.charged_kw > 0:
                RunTotals.add(
                    totals.charged_kwh_by_asset, asset.asset_id, asset.charged_kw * TICK_HOURS
                )
            if asset.fuel_kwh is not None:
                fuel_now[asset.asset_id] = asset.fuel_kwh

    for genset_id, start_kwh in fuel_start.items():
        burned = max(0.0, start_kwh - fuel_now.get(genset_id, start_kwh))
        if burned <= 0:
            continue
        totals.genset_fuel_kwh_used += burned
        RunTotals.add(totals.fuel_kwh_used_by_genset, genset_id, burned)
        RunTotals.add(totals.produced_kwh_by_asset, genset_id, burned)

    horizon = n_ticks if n_ticks is not None else len(records)
    return ScenarioResult(
        essential_served_kwh_by_tier=totals.essential_served,
        essential_shed_kwh_by_tier=totals.essential_shed,
        comfort_served_kwh_by_tier=totals.comfort_served,
        comfort_shed_kwh_by_tier=totals.comfort_shed,
        survival_hours_by_tier=survival_hours(totals.first_material_shed_tick, horizon),
        max_island_cell_count=max_island_cells,
        ticks_with_active_pooling=ticks_pooling,
        ev_discharged_kwh_by_fleet_type=totals.ev_discharged_kwh,
        battery_discharged_kwh=totals.battery_discharged_kwh,
        genset_fuel_kwh_used=totals.genset_fuel_kwh_used,
        strict_survival_hours_by_tier=survival_hours(totals.first_any_shed_tick, horizon),
        import_cap_shed_kwh=totals.import_cap_shed_kwh,
        ticks_import_cap_enforced=totals.ticks_import_cap_enforced,
        produced_kwh_by_asset=totals.produced_kwh_by_asset,
        charged_kwh_by_asset=totals.charged_kwh_by_asset,
        fuel_kwh_used_by_genset=totals.fuel_kwh_used_by_genset,
    )


def _cell_results(record: TickRecord) -> dict[str, CellDispatchResult]:
    """`TickRecord.cells` back into the per-cell shape `RunTotals.accumulate` folds.

    `grid_kw`/`der_kw` are not recoverable per cell from a record and `accumulate` does not read
    them, so they are left at zero rather than guessed at.
    """
    by_cell: dict[str, dict[Tier, TierDispatch]] = {}
    for row in record.cells:
        by_cell.setdefault(row.cell_id, {})[Tier(row.tier)] = TierDispatch(
            essential_served_kw=row.essential_served_kw,
            essential_shed_kw=row.essential_shed_kw,
            comfort_served_kw=row.comfort_served_kw,
            comfort_shed_kw=row.comfort_shed_kw,
        )
    zero = TierDispatch(0.0, 0.0, 0.0, 0.0)
    return {
        cell_id: CellDispatchResult(
            dispatch_by_tier={tier: tiers.get(tier, zero) for tier in Tier},
            grid_kw=0.0,
            der_kw=0.0,
        )
        for cell_id, tiers in by_cell.items()
    }
