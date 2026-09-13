"""Aggregation both ways: fleet -> MILP storage specs, and cluster setpoint -> per-charger commands.

The MILP dispatches *clusters* (docs/PLAN.md 6.6): one storage asset per cell per fleet type, with
summed energy and power and a reserve floor. Two translations are needed around it.

Upwards, `ev_cluster_storage_specs` and `battery_storage_specs` project each asset's per-tick
availability, cold derate and reserve into the `StorageSpec` the model consumes -- the projection
that lets a 24-hour horizon respect a commute pattern it cannot otherwise see.

Downwards, `ChargerFleet` (cluster setpoint -> per-charger commands) now lives in
`engine/charger_fleet.py`, because the Stepper applies it every tick; it is re-exported here.

The storage conventions -- only the V2G pool is dispatchable, cold hides energy from extraction --
are shared with `engine/der_dynamics.py`, which documents them.
"""

from __future__ import annotations

from lumen_sim.data.synth_fleet import cold_weather_capacity_factor
from lumen_sim.domain import Battery, EVCluster
from lumen_sim.engine.charger_fleet import ChargerFleet, build_charger_fleets
from lumen_sim.engine.clock import TICKS_PER_HOUR
from lumen_sim.engine.der_dynamics import v2g_pool_capacity_kwh
from lumen_sim.optim.problem import StorageSpec

__all__ = [
    "ChargerFleet",
    "battery_storage_specs",
    "build_charger_fleets",
    "ev_cluster_storage_specs",
]

EV_ETA_CHARGE = 0.95
EV_ETA_DISCHARGE = 0.95
BATTERY_ETA_CHARGE = 0.95
BATTERY_ETA_DISCHARGE = 0.95


def ev_cluster_storage_specs(
    clusters: tuple[EVCluster, ...],
    energy_kwh_by_cluster: dict[str, float],
    start_hour: int,
    temps_c: tuple[float, ...],
    ticks_per_hour: int = TICKS_PER_HOUR,
    hours: tuple[int, ...] | None = None,
) -> tuple[StorageSpec, ...]:
    """Projects each cluster's V2G pool over `len(temps_c)` ticks from `start_hour`.

    Per tick: charge power is the pool's share of the plugged-in charge rating; discharge power
    scales with availability and the cold derate (the V2G share is already inside
    `p_discharge_kw_total`, see `synth_fleet` -- it must not be applied twice). The energy ceiling
    is the nominal pool capacity; cold enters as `extraction_factor`, the share of stored energy
    above the reserve that can be delivered (the engine's convention, `der_dynamics`). The reserve
    floor is the owner's, and absolute: `energy_kwh_by_cluster` supplies the pool energy the
    Stepper is tracking. `hours` gives the wall-clock hour of each tick explicitly, for a
    non-uniform horizon whose tail intervals are longer than 15 minutes (see
    `OptimProblem.dt_at`); without it the hour advances uniformly from `start_hour`.
    """
    specs: list[StorageSpec] = []
    for cluster in clusters:
        capacity = v2g_pool_capacity_kwh(cluster)
        charge_kw: list[float] = []
        discharge_kw: list[float] = []
        extraction: list[float] = []
        for tick, temp_c in enumerate(temps_c):
            hour = hours[tick] % 24 if hours is not None else (start_hour + tick // ticks_per_hour) % 24
            availability = cluster.availability_by_hour[hour]
            cold = cold_weather_capacity_factor(temp_c)
            charge_kw.append(cluster.p_charge_kw_total * availability * cluster.v2g_share)
            discharge_kw.append(cluster.p_discharge_kw_total * availability * cold)
            extraction.append(cold)
        specs.append(
            StorageSpec(
                id=cluster.id,
                cell_id=cluster.cell_id,
                energy_kwh_0=energy_kwh_by_cluster.get(cluster.id, capacity * cluster.soc_mean),
                reserve_kwh=capacity * cluster.reserve_soc_mean,
                usable_kwh=(capacity,) * len(temps_c),
                p_charge_kw=tuple(charge_kw),
                p_discharge_kw=tuple(discharge_kw),
                eta_charge=EV_ETA_CHARGE,
                eta_discharge=EV_ETA_DISCHARGE,
                extraction_factor=tuple(extraction),
            )
        )
    return tuple(specs)


def battery_storage_specs(
    batteries: tuple[Battery, ...], energy_kwh_by_battery: dict[str, float], n_ticks: int
) -> tuple[StorageSpec, ...]:
    """Stationary batteries: constant power ratings, no availability curve, no owner reserve.

    T0-D siren and ESTER-radio backup packs (M4) are modelled as batteries, and they are exactly
    the case that must be dischargeable to empty -- hence a zero reserve floor.
    """
    return tuple(
        StorageSpec(
            id=battery.id,
            cell_id=battery.cell_id,
            energy_kwh_0=energy_kwh_by_battery.get(battery.id, battery.capacity_kwh * battery.soc),
            reserve_kwh=0.0,
            usable_kwh=(battery.capacity_kwh,) * n_ticks,
            p_charge_kw=(battery.p_charge_kw,) * n_ticks,
            p_discharge_kw=(battery.p_discharge_kw,) * n_ticks,
            eta_charge=BATTERY_ETA_CHARGE,
            eta_discharge=BATTERY_ETA_DISCHARGE,
        )
        for battery in batteries
    )
