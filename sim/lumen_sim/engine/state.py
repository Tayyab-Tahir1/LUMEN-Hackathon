"""Core data types for the widened Controller protocol (S2-fixes H1): `SimState` (now),
`ForecastWindow` (near future), `Actions` (what a controller can command).

`Stepper` builds `SimState`/`ForecastWindow`, calls `Controller.decide`, and owns every resulting
DER state update (EV SoC, genset fuel-as-energy, battery SoC, cold derate) -- controllers never
mutate DER state themselves, they only emit setpoints. See docs/ENGINE.md for the full tick order.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from lumen_sim.data.synth_loads import TierDemand
from lumen_sim.domain import Tier


@dataclass(frozen=True)
class EVClusterRuntime:
    """Per-tick dynamic state for one EVCluster (static rating lives on the domain `EVCluster`)."""

    id: str
    cell_id: str
    soc_mean: float  # 0-1 SoC of the V2G pool, before reserve/cold-derate adjustments
    available_kwh: float  # deliverable pool energy above the reserve floor, after cold derate
    available_kw_charge: float
    available_kw_discharge: float
    reserve_soc: float
    v2g_share: float
    # share of stored energy above the reserve that can be delivered this tick (cold derate, H3)
    extraction_factor: float = 1.0


@dataclass(frozen=True)
class GensetRuntime:
    id: str
    cell_id: str
    kw: float
    fuel_kwh: float
    min_load_frac: float
    on: bool


@dataclass(frozen=True)
class BatteryRuntime:
    id: str
    cell_id: str
    capacity_kwh: float
    p_charge_kw: float
    p_discharge_kw: float
    soc: float


@dataclass(frozen=True)
class DerState:
    """Every DER asset's current runtime state, this tick."""

    ev_clusters: tuple[EVClusterRuntime, ...] = ()
    gensets: tuple[GensetRuntime, ...] = ()
    batteries: tuple[BatteryRuntime, ...] = ()


@dataclass(frozen=True)
class SimState:
    """Everything a controller needs to know about the current tick."""

    tick: int
    energised_cells: frozenset[str]
    damaged_edges: frozenset[frozenset[str]]
    islands: tuple[frozenset[str], ...]
    demand_by_cell: dict[str, dict[Tier, TierDemand]]
    der: DerState
    grid_import_cap_kw: float | None
    weather_now_c: float


@dataclass(frozen=True)
class ForecastWindow:
    """The next N ticks' known/forecast conditions -- lookahead only, not ground truth for the
    current tick (that's `SimState`). PV is not yet a modelled asset (S2 has none), so no PV
    field exists here yet; EV availability lives on each cluster's own availability curve rather
    than a separate forecast field.
    """

    ticks: tuple[int, ...]
    demand_by_cell: tuple[dict[str, dict[Tier, TierDemand]], ...]
    temperature_c: tuple[float, ...]
    grid_import_cap_kw: tuple[float | None, ...]


# How far a controller's DER may reach (docs/ENGINE.md, "Islanding modes"). `site_local`: each asset
# feeds only its own host site, as behind a transfer switch -- current practice. `coordinated`:
# dark cells pool DER across feeder islands with energised transit -- what Lumen adds.
IslandingMode = Literal["site_local", "coordinated"]


@dataclass(frozen=True)
class Actions:
    """One tick's controller decision under the widened protocol.

    `der_setpoints_kw` is keyed by EVCluster/Battery asset id, signed kW (negative =
    discharge/export, matching `chargers.Charger.setpoint_kw`'s convention) -- only the discharge
    (negative) side contributes to island supply in S2; a positive (charging) setpoint is recorded
    for SoC bookkeeping but does not compete in the tier-priority dispatch (a controller requesting
    charging during a shortage is expected to know better -- the MILP in S3 enforces this exactly).
    `genset_on` / `genset_level_kw` are keyed by Genset asset id; the Stepper enforces
    `min_load_frac` and remaining fuel, not the controller. `pv_curtailment_kw` and `alerts` are
    forward-looking hooks -- always empty in S2 (no PV assets, no alert consumer yet).
    """

    forced_off_cells: frozenset[str] = frozenset()
    der_setpoints_kw: dict[str, float] = field(default_factory=dict)
    genset_on: dict[str, bool] = field(default_factory=dict)
    genset_level_kw: dict[str, float] = field(default_factory=dict)
    pv_curtailment_kw: dict[str, float] = field(default_factory=dict)
    alerts: tuple[tuple[str, str], ...] = ()
    tier_exempt: bool = False
    islanding_mode: IslandingMode = "site_local"
    # S9: DER in fully energised, un-cut cells serves its own cell's load and so relieves the import
    # cap (docs/ENGINE.md "Grid-connected DER"). Off, energised-cell DER setpoints are ignored.
    grid_connected_der: bool = False
    # asset id -> (planned kW, applied kW): where an emitted intent departs from the optimiser's plan
    planned_vs_applied: dict[str, tuple[float, float]] = field(default_factory=dict)
