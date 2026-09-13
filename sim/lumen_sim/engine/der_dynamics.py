"""Stepper-owned DER runtime updates (S2-fixes H1/M2/M6): EV cluster availability with cold
derate, genset fuel-as-energy with the min-load constraint, battery passthrough.

Every function here is a pure `static + inputs -> Runtime` computation, called fresh each tick by
`Stepper` -- no function mutates or reads back its own previous output.

S3-fixes (H3/M4) settle two conventions used identically here and in `optim/aggregation.py`:

- **Only the V2G pool is dispatchable.** A cluster's dispatchable pack is its V2G-capable subset:
  energy capacity `capacity_kwh_total x v2g_share` (`v2g_pool_capacity_kwh`), charge power scaled by
  the same share. `p_discharge_kw_total` already carries the share (see `synth_fleet`). The energy
  the Stepper tracks per cluster is the pool's, and `soc_mean` is the pool's SoC.
- **Cold hides energy from extraction; it does not shrink the pack.** At factor `f(T)` only
  `f x (energy - reserve)` can be delivered, and delivering `x` kWh at efficiency `eta` drains
  `x / (eta x f)` kWh of stored energy. Charging fills to the nominal pool capacity.

S3 adds storage SoC integration: `ev_cluster_runtime` and `battery_runtime` take the pack energy
the `Stepper` is tracking (`energy_kwh`) and derive SoC, usable headroom and power from it. Passing
`None` keeps the S2 behaviour of recomputing from the asset's static `soc_mean`, which is still what
a scenario with no storage setpoints does. Genset fuel works the same way it did in S2: the caller
threads `GensetRuntime.fuel_kwh` from one tick's output into the next tick's `genset_runtime` call.
"""

from __future__ import annotations

from lumen_sim.data.synth_fleet import cold_weather_capacity_factor
from lumen_sim.domain import Battery, EVCluster, Genset
from lumen_sim.engine.clock import TICK_HOURS
from lumen_sim.engine.state import BatteryRuntime, EVClusterRuntime, GensetRuntime


def v2g_pool_capacity_kwh(static: EVCluster) -> float:
    """Energy capacity of the cluster's V2G-capable subset -- the only part that can be dispatched."""
    return static.capacity_kwh_total * static.v2g_share


def ev_cluster_runtime(
    static: EVCluster, hour: int, temp_c: float, energy_kwh: float | None = None
) -> EVClusterRuntime:
    """The V2G pool's deliverable energy above the reserve floor, cold-derated (module docstring);
    power ratings scaled by this hour's plug-in availability, discharge also cold-derated.

    `energy_kwh` is the pool energy the Stepper is currently tracking; `None` falls back to the
    static `soc_mean` (an asset nothing has dispatched yet).
    """
    availability = static.availability_by_hour[hour]
    capacity = v2g_pool_capacity_kwh(static)
    energy = capacity * static.soc_mean if energy_kwh is None else max(0.0, energy_kwh)
    soc = energy / capacity if capacity > 0 else 0.0
    above_reserve_kwh = max(0.0, energy - capacity * static.reserve_soc_mean)
    cold_factor = cold_weather_capacity_factor(temp_c)
    return EVClusterRuntime(
        id=static.id,
        cell_id=static.cell_id,
        soc_mean=soc,
        available_kwh=above_reserve_kwh * cold_factor,
        available_kw_charge=static.p_charge_kw_total * availability * static.v2g_share,
        available_kw_discharge=static.p_discharge_kw_total * availability * cold_factor,
        reserve_soc=static.reserve_soc_mean,
        v2g_share=static.v2g_share,
        extraction_factor=cold_factor,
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


def battery_runtime(static: Battery, energy_kwh: float | None = None) -> BatteryRuntime:
    """A stationary battery (including the T0-D siren/ESTER backup packs of M4) at the SoC the
    Stepper is tracking; `energy_kwh=None` falls back to the asset's static `soc`.
    """
    capacity = static.capacity_kwh
    energy = capacity * static.soc if energy_kwh is None else max(0.0, energy_kwh)
    soc = min(1.0, energy / capacity) if capacity > 0 else 0.0
    return BatteryRuntime(
        id=static.id, cell_id=static.cell_id, capacity_kwh=capacity,
        p_charge_kw=static.p_charge_kw, p_discharge_kw=static.p_discharge_kw, soc=soc,
    )
