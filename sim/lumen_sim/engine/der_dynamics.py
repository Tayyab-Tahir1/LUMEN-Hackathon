"""Stepper-owned DER runtime updates (S2-fixes H1/M2/M6): EV cluster availability with cold
derate, genset fuel-as-energy with the min-load constraint, battery passthrough.

Every function here is a pure `static + inputs -> Runtime` computation, called fresh each tick by
`Stepper` -- no function mutates or reads back its own previous output. EV cluster SoC is *not*
dynamically charged/discharged in S2 (no baseline controller issues an EV setpoint -- see
docs/ENGINE.md), so `ev_cluster_runtime` recomputes `available_kwh`/`available_kw_*` fresh from
the cluster's constant `soc_mean` every tick rather than integrating a running balance; genset fuel
is the one asset that genuinely depletes over a run, tracked by the caller threading
`GensetRuntime.fuel_kwh` from one tick's output into the next tick's `genset_runtime` call.
"""

from __future__ import annotations

from lumen_sim.data.synth_fleet import cold_weather_capacity_factor
from lumen_sim.domain import Battery, EVCluster, Genset
from lumen_sim.engine.clock import TICK_HOURS
from lumen_sim.engine.state import BatteryRuntime, EVClusterRuntime, GensetRuntime


def ev_cluster_runtime(static: EVCluster, hour: int, temp_c: float) -> EVClusterRuntime:
    """Usable energy above the reserve floor, cold-derated; power ratings scaled by this hour's
    plug-in availability (and, for discharge, cold-derated too -- a derated pack also degrades
    how much it can push out)."""
    availability = static.availability_by_hour[hour]
    usable_kwh = static.capacity_kwh_total * max(0.0, static.soc_mean - static.reserve_soc_mean)
    cold_factor = cold_weather_capacity_factor(temp_c)
    return EVClusterRuntime(
        id=static.id,
        cell_id=static.cell_id,
        soc_mean=static.soc_mean,
        available_kwh=usable_kwh * cold_factor,
        available_kw_charge=static.p_charge_kw_total * availability,
        available_kw_discharge=static.p_discharge_kw_total * availability * cold_factor,
        reserve_soc=static.reserve_soc_mean,
        v2g_share=static.v2g_share,
    )


def genset_runtime(static: Genset, fuel_kwh: float, needs_backup: bool) -> GensetRuntime:
    """A genset is `on` only when backup is actually needed *and* remaining fuel covers at least
    one tick at its minimum-load operating point (M1/M2) -- otherwise it offers zero capacity
    this tick rather than running below its rated floor.
    """
    min_load_kwh_per_tick = static.min_load_frac * static.kw * TICK_HOURS
    on = needs_backup and fuel_kwh >= min_load_kwh_per_tick
    return GensetRuntime(
        id=static.id, cell_id=static.cell_id, kw=static.kw, fuel_kwh=fuel_kwh,
        min_load_frac=static.min_load_frac, on=on,
    )


def burn_genset_fuel(runtime: GensetRuntime, actual_kw_drawn: float) -> GensetRuntime:
    """Depletes `fuel_kwh` by the energy actually produced this tick (M2: fuel as an energy
    budget, burned proportional to output -- not a flat per-tick decrement regardless of load)."""
    burned = max(0.0, actual_kw_drawn) * TICK_HOURS
    return GensetRuntime(
        id=runtime.id, cell_id=runtime.cell_id, kw=runtime.kw,
        fuel_kwh=max(0.0, runtime.fuel_kwh - burned),
        min_load_frac=runtime.min_load_frac, on=runtime.on,
    )


def battery_runtime(static: Battery) -> BatteryRuntime:
    """No stationary batteries exist in the S2 Tallinn snapshot (see `synth_fleet.build_pv_and_
    batteries`) -- a straight passthrough, kept here so callers have one place to build every DER
    runtime type uniformly, ready for S8 preset authoring.
    """
    return BatteryRuntime(
        id=static.id, cell_id=static.cell_id, capacity_kwh=static.capacity_kwh,
        p_charge_kw=static.p_charge_kw, p_discharge_kw=static.p_discharge_kw, soc=static.soc,
    )
