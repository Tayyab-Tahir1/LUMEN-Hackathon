"""Solver-agnostic input and output for the dispatch MILP.

Everything the optimiser needs is a plain frozen dataclass here, so a toy 2-cell test case and
the 119-cell Tallinn snapshot are built the same way and `model.py` never reaches back into the
engine. Symbols map one-to-one onto docs/MODEL.md; the SoC recursion follows the LP-EMS
formulation (Tahir, eq. (3)-(4)) extended with a reserve floor and per-tick availability.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from lumen_sim.domain import Tier
from lumen_sim.engine.clock import TICK_HOURS

# --- objective coefficients ------------------------------------------------------------------
# One "utility unit" is the value of serving 1 kWh of T3 essential load, so the tier weights
# (1000/1000/100/10/1/0.1) are the natural scale and every cost below is quoted against it.
COMFORT_EPSILON = 0.1  # one kWh of comfort is worth 10 % of the same tier's essential kWh
C_FUEL_PER_KWH = 0.20  # diesel: dearer than T3 comfort (0.1), cheaper than T2 comfort (1.0)
C_DEG_PER_KWH = 0.02  # battery/EV throughput; strictly > 0 so charge and discharge never coincide
C_SHED_WEIGHT = 0.5  # partial-essential credit, scaled by the tier weight (see docs/MODEL.md)
C_IMPORT_PER_KWH = 0.005  # grid is the cheapest source but not free, so PV is used ahead of it
C_SPILL_PER_KWH = 0.001  # dumped surplus: makes min-load operation feasible without paying for it
GRID_FORMING_FRACTION = 0.05  # an island needs a former rated at >= 5 % of the load it carries


@dataclass(frozen=True)
class ObjectiveWeights:
    """Every coefficient in the objective, in utility units per kWh (see module docstring)."""

    tier_weights: dict[Tier, float] = field(default_factory=lambda: {t: t.weight for t in Tier})
    comfort_epsilon: float = COMFORT_EPSILON
    c_fuel: float = C_FUEL_PER_KWH
    c_deg: float = C_DEG_PER_KWH
    c_shed: float = C_SHED_WEIGHT
    c_import: float = C_IMPORT_PER_KWH
    c_spill: float = C_SPILL_PER_KWH
    grid_forming_fraction: float = GRID_FORMING_FRACTION

    def weight(self, tier: Tier) -> float:
        return self.tier_weights.get(tier, tier.weight)


@dataclass(frozen=True)
class LoadSpec:
    """One cell's demand for one tier over the horizon, essential and comfort split."""

    cell_id: str
    tier: Tier
    essential_kw: tuple[float, ...]
    comfort_kw: tuple[float, ...]


@dataclass(frozen=True)
class StorageSpec:
    """An EV cluster or stationary battery: a power-and-energy asset with a reserve floor.

    `usable_kwh[t]` is the upper bound on stored energy at tick `t`; `reserve_kwh` is the
    owner-reserved floor the optimiser may never cross. `extraction_factor[t]` is the share of
    stored energy that can be delivered at tick `t` -- the cold derate for EV clusters; `None` means 1.
    `departure_min_kwh` maps a tick to the minimum energy the pack must hold at the end of it,
    for fleets with a known departure time.
    """

    id: str
    cell_id: str
    energy_kwh_0: float
    reserve_kwh: float
    usable_kwh: tuple[float, ...]
    p_charge_kw: tuple[float, ...]
    p_discharge_kw: tuple[float, ...]
    eta_charge: float = 0.95
    eta_discharge: float = 0.95
    departure_min_kwh: dict[int, float] = field(default_factory=dict)
    extraction_factor: tuple[float, ...] | None = None

    def extraction_at(self, tick: int) -> float:
        return 1.0 if self.extraction_factor is None else self.extraction_factor[tick]


@dataclass(frozen=True)
class GensetSpec:
    """A fuel-limited generator: on/off binary, minimum load when on, energy budget over the run.

    `grid_parallel_max_kw[t]` bounds output at ticks where the genset's cell is energised: running
    in parallel with a live feeder it may only offset the load of the site it is wired to, never
    export (S9 grid-connected DER). `None` leaves energised-cell output bounded by the rating only,
    which is the pre-S9 model exactly.
    """

    id: str
    cell_id: str
    kw: float
    min_load_frac: float
    fuel_kwh: float
    grid_parallel_max_kw: tuple[float, ...] | None = None


@dataclass(frozen=True)
class PVSpec:
    """A curtailable PV asset: output is free but bounded above by the irradiance forecast."""

    id: str
    cell_id: str
    forecast_kw: tuple[float, ...]


@dataclass(frozen=True)
class EdgeSpec:
    """A feeder tie between two cells. Flow is signed a -> b and bounded by `cap_kw` when usable."""

    a: str
    b: str
    cap_kw: float
    usable: tuple[bool, ...]


@dataclass(frozen=True)
class OptimProblem:
    """One rolling-horizon dispatch problem: `n_ticks` intervals of `dt_h` hours each.

    `energised=None` means no cell has grid supply at any tick (a full blackout);
    `grid_import_cap_kw=None` means the import cap is unlimited at every tick.
    """

    cells: tuple[str, ...]
    n_ticks: int
    loads: tuple[LoadSpec, ...] = ()
    storages: tuple[StorageSpec, ...] = ()
    gensets: tuple[GensetSpec, ...] = ()
    pvs: tuple[PVSpec, ...] = ()
    edges: tuple[EdgeSpec, ...] = ()
    energised: tuple[frozenset[str], ...] | None = None
    grid_import_cap_kw: tuple[float | None, ...] | None = None
    weights: ObjectiveWeights = field(default_factory=ObjectiveWeights)
    dt_h: float = TICK_HOURS
    tick_hours: tuple[float, ...] | None = None  # per-tick interval length; None = uniform `dt_h`
    binary_ticks: int | None = None  # None = binary survival semantics over the whole horizon

    def dt_at(self, tick: int) -> float:
        """Interval length of `tick` in hours. A rolling-horizon controller can make the tail
        coarser than the head (the tail only shapes the first tick's decision) -- see
        `MilpController.horizon_tick_hours`.
        """
        if self.tick_hours is None:
            return self.dt_h
        return self.tick_hours[tick]

    def energised_at(self, tick: int) -> frozenset[str]:
        if self.energised is None:
            return frozenset()
        return self.energised[tick]

    def import_cap_at(self, tick: int) -> float | None:
        if self.grid_import_cap_kw is None:
            return None
        return self.grid_import_cap_kw[tick]

    def binary_horizon(self) -> int:
        """How many leading ticks carry true binary survival/commitment semantics.

        Beyond it the indicator and the genset commitment relax to [0, 1] -- only the first tick
        is ever applied, so the tail only has to be directionally right, and relaxing it is what
        keeps a 24-hour horizon inside the 2-second solve budget (see docs/MODEL.md).
        """
        if self.binary_ticks is None:
            return self.n_ticks
        return max(0, min(self.n_ticks, self.binary_ticks))


@dataclass(frozen=True)
class OptimSolution:
    """The solved schedule. Keys are `(cell, tier, tick)` or `(asset_id, tick)` throughout."""

    status: str
    objective: float
    solve_seconds: float
    served_essential_kw: dict[tuple[str, Tier, int], float]
    served_comfort_kw: dict[tuple[str, Tier, int], float]
    essential_indicator: dict[tuple[str, Tier, int], int]
    storage_charge_kw: dict[tuple[str, int], float]
    storage_discharge_kw: dict[tuple[str, int], float]
    storage_energy_kwh: dict[tuple[str, int], float]
    genset_kw: dict[tuple[str, int], float]
    genset_on: dict[tuple[str, int], bool]
    pv_kw: dict[tuple[str, int], float]
    grid_import_kw: dict[tuple[str, int], float]
    edge_flow_kw: dict[tuple[tuple[str, str], int], float]
    spill_kw: dict[tuple[str, int], float]
    warm_start: dict[str, float]
    search_seconds: float = 0.0  # HiGHS search only; `solve_seconds` also includes model translation

    @property
    def is_usable(self) -> bool:
        """Whether the controller may act on this solution (optimal, or a feasible incumbent)."""
        return self.status in ("Optimal", "Feasible")

    def to_records(self) -> list[dict]:
        """The schedule as flat JSON rows (S4 prerequisite P2): one row per series, id and tick,
        with no tuple keys. Power rows carry `kw`, energy rows `kwh`, indicator rows `value`."""
        rows: list[dict] = []
        for series in ("served_essential_kw", "served_comfort_kw"):
            for (cell, tier, tick), kw in getattr(self, series).items():
                rows.append({"series": series, "cell_id": cell, "tier": tier.value, "tick": tick, "kw": kw})
        for (cell, tier, tick), value in self.essential_indicator.items():
            rows.append({"series": "essential_indicator", "cell_id": cell, "tier": tier.value,
                         "tick": tick, "value": value})
        for series in ("storage_charge_kw", "storage_discharge_kw", "genset_kw", "pv_kw"):
            for (asset_id, tick), kw in getattr(self, series).items():
                rows.append({"series": series, "asset_id": asset_id, "tick": tick, "kw": kw})
        for (asset_id, tick), kwh in self.storage_energy_kwh.items():
            rows.append({"series": "storage_energy_kwh", "asset_id": asset_id, "tick": tick, "kwh": kwh})
        for (asset_id, tick), on in self.genset_on.items():
            rows.append({"series": "genset_on", "asset_id": asset_id, "tick": tick, "value": on})
        for series in ("grid_import_kw", "spill_kw"):
            for (cell, tick), kw in getattr(self, series).items():
                rows.append({"series": series, "cell_id": cell, "tick": tick, "kw": kw})
        for ((a, b), tick), kw in self.edge_flow_kw.items():
            rows.append(
                {"series": "edge_flow_kw", "from_cell_id": a, "to_cell_id": b, "tick": tick, "kw": kw}
            )
        return rows
