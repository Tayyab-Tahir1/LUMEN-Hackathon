"""Stepper-side energy bookkeeping: UPS-style backup packs, depletion by delivered energy, charging.

Split out of `stepper.py` so the tick loop stays readable. Every function works on the dicts the
Stepper owns (`fuel_kwh_by_genset_id`, `energy_kwh_by_storage_id`) and updates them in place --
they are the run's private mutable state, never shared with a controller.
"""

from __future__ import annotations

from lumen_sim.domain import FleetType
from lumen_sim.engine.clock import TICK_HOURS
from lumen_sim.engine.der_sources import DerKind, DerSource, charge_energy_kwh
from lumen_sim.engine.kpi import RunTotals
from lumen_sim.engine.state import BatteryRuntime, DerState


def with_autonomous_backup(
    setpoints_kw: dict[str, float],
    batteries: tuple[BatteryRuntime, ...],
    backup_ids: frozenset[str],
    dark_cells: frozenset[str],
) -> dict[str, float]:
    """The controller's storage setpoints plus a full-power discharge request for every UPS-style
    backup pack in a fully-down cell (hazard or non-exempt cut) the controller left uncommanded."""
    setpoints = dict(setpoints_kw)
    for battery in batteries:
        if battery.id in backup_ids and battery.id not in setpoints and battery.cell_id in dark_cells:
            setpoints[battery.id] = -battery.p_discharge_kw
    return setpoints


def deplete_sources(
    produced_by_asset: dict[str, float],
    sources: tuple[DerSource, ...],
    fuel_kwh_by_genset_id: dict[str, float],
    energy_kwh_by_storage_id: dict[str, float],
    fleet_type_by_cluster: dict[str, FleetType],
    totals: RunTotals,
) -> None:
    """Burns fuel and drains packs by the energy each source actually delivered this tick.

    A storage source drains `delivered / eta_discharge`, where an EV source's efficiency already
    includes its cold extraction factor (`der_sources.storage_sources`).
    """
    for source in sources:
        produced_kw = produced_by_asset.get(source.asset_id, 0.0)
        if produced_kw <= 0:
            continue
        delivered_kwh = produced_kw * TICK_HOURS
        if source.kind is DerKind.genset:
            available = fuel_kwh_by_genset_id[source.asset_id]
            burned = min(available, delivered_kwh)
            fuel_kwh_by_genset_id[source.asset_id] = available - burned
            totals.genset_fuel_kwh_used += burned
            totals.add(totals.fuel_kwh_used_by_genset, source.asset_id, burned)
            totals.add(totals.produced_kwh_by_asset, source.asset_id, burned)
            continue
        stored = energy_kwh_by_storage_id[source.asset_id]
        drawn_kwh = min(delivered_kwh / source.eta_discharge, stored)
        energy_kwh_by_storage_id[source.asset_id] = stored - drawn_kwh
        totals.add(totals.produced_kwh_by_asset, source.asset_id, delivered_kwh)
        fleet_type = fleet_type_by_cluster.get(source.asset_id)
        if fleet_type is None:
            totals.battery_discharged_kwh += delivered_kwh
        else:
            totals.ev_discharged_kwh[fleet_type] += delivered_kwh


def apply_charging(
    setpoints_kw: dict[str, float],
    der: DerState,
    grid_served_cells: frozenset[str],
    energy_kwh_by_storage_id: dict[str, float],
    capacity_kwh_by_storage_id: dict[str, float],
    eta_charge: float,
    totals: RunTotals,
) -> dict[str, float]:
    """Applies positive (import) setpoints in grid-served cells, filling each pack at most to its
    nominal capacity (an EV cluster's V2G pool). Returns the grid-side kW each pack drew."""
    charge_power = {c.id: c.available_kw_charge for c in der.ev_clusters}
    charge_power.update({b.id: b.p_charge_kw for b in der.batteries})
    cell_by_id = {c.id: c.cell_id for c in der.ev_clusters}
    cell_by_id.update({b.id: b.cell_id for b in der.batteries})

    drawn_kw: dict[str, float] = {}
    for asset_id, setpoint_kw in setpoints_kw.items():
        if setpoint_kw <= 0 or cell_by_id.get(asset_id) not in grid_served_cells:
            continue
        stored = energy_kwh_by_storage_id.get(asset_id, 0.0)
        headroom = max(0.0, capacity_kwh_by_storage_id.get(asset_id, 0.0) - stored)
        added = charge_energy_kwh(setpoint_kw, charge_power.get(asset_id, 0.0), headroom, eta_charge)
        if added <= 0:
            continue
        energy_kwh_by_storage_id[asset_id] = stored + added
        drawn_kw[asset_id] = added / (eta_charge * TICK_HOURS)
        totals.add(totals.charged_kwh_by_asset, asset_id, added / eta_charge)
    return drawn_kw
