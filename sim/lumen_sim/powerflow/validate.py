"""Runs a load flow against one tick's dispatched injections and flags voltage/thermal violations.

`validate_dispatch` mutates the `loads`/`sgen` tables of the `pandapower.pandapowerNet` it is given
(clearing and rebuilding them each call) then runs `pandapower.runpp` -- callers should give it their
own network per city/district rather than sharing one across concurrent calls. `PowerflowCache`
memoises the result per `(run_id, tick)` for the API, since a network solve is not free and the API
may be asked for the same tick's powerflow more than once (docs/briefs/S4-lumen-api.md).
"""

from __future__ import annotations

import math
import threading
from collections.abc import Callable
from dataclasses import dataclass, field

import pandapower as pp

VOLTAGE_LOW_PU = 0.9
VOLTAGE_HIGH_PU = 1.1
LOADING_HIGH_PCT = 100.0


@dataclass(frozen=True)
class PowerflowResult:
    converged: bool
    bus_voltages_pu: dict[str, float] = field(default_factory=dict)  # cell_id -> vm_pu
    line_loadings_pct: dict[str, float] = field(default_factory=dict)  # line name -> loading %
    violations: list[str] = field(default_factory=list)


def _clear_injections(net: pp.pandapowerNet) -> None:
    net.load.drop(net.load.index, inplace=True)
    net.sgen.drop(net.sgen.index, inplace=True)


def validate_dispatch(
    net: pp.pandapowerNet,
    bus_by_cell: dict[str, int],
    cell_loads_kw: dict[str, float],
    asset_injections_kw: dict[str, tuple[str, float]],
) -> PowerflowResult:
    """`cell_loads_kw`: cell_id -> served kW (this tick's essential+comfort served load).
    `asset_injections_kw`: asset_id -> (cell_id, produced kW), from `TickRecord.der`."""
    _clear_injections(net)
    for cell_id, kw in cell_loads_kw.items():
        bus = bus_by_cell.get(cell_id)
        if bus is None or kw <= 0:
            continue
        pp.create_load(net, bus=bus, p_mw=kw / 1000.0, name=f"load-{cell_id}")
    for asset_id, (cell_id, kw) in asset_injections_kw.items():
        bus = bus_by_cell.get(cell_id)
        if bus is None or kw <= 0:
            continue
        pp.create_sgen(net, bus=bus, p_mw=kw / 1000.0, name=f"gen-{asset_id}")

    try:
        pp.runpp(net)
    except pp.LoadflowNotConverged:
        return PowerflowResult(converged=False, violations=["load flow did not converge"])

    cell_by_bus = {bus: cell_id for cell_id, bus in bus_by_cell.items()}
    voltages: dict[str, float] = {}
    unsupplied: list[str] = []
    for bus, vm_pu in net.res_bus["vm_pu"].items():
        cell_id = cell_by_bus.get(bus)
        if cell_id is None:
            continue
        if math.isnan(vm_pu):
            unsupplied.append(cell_id)
        else:
            voltages[cell_id] = float(vm_pu)
    # S4-fixes M7: zip against `net.line["in_service"]` directly (same row order as `res_line`)
    # instead of a `.loc[name == ...]` boolean-mask lookup per line, which was O(n) per line (so
    # O(n^2) overall) and also broke silently for two lines sharing a name.
    loadings = {
        str(name): float(pct)
        for name, pct, in_service in zip(
            net.line["name"], net.res_line["loading_percent"], net.line["in_service"], strict=True
        )
        if in_service
    }

    violations: list[str] = [f"bus {cell_id}: no supply path (isolated)" for cell_id in sorted(unsupplied)]
    for cell_id, vm_pu in sorted(voltages.items()):
        if vm_pu < VOLTAGE_LOW_PU:
            violations.append(f"bus {cell_id}: {vm_pu:.3f} p.u. < {VOLTAGE_LOW_PU} p.u.")
        elif vm_pu > VOLTAGE_HIGH_PU:
            violations.append(f"bus {cell_id}: {vm_pu:.3f} p.u. > {VOLTAGE_HIGH_PU} p.u.")
    for line_name, pct in sorted(loadings.items()):
        if pct > LOADING_HIGH_PCT:
            violations.append(f"line {line_name}: {pct:.1f}% > {LOADING_HIGH_PCT:.0f}%")

    return PowerflowResult(
        converged=True, bus_voltages_pu=voltages, line_loadings_pct=loadings, violations=violations
    )


@dataclass
class PowerflowCache:
    """Per-`(run_id, tick)` memoisation. No eviction policy: a hackathon demo run is short-lived
    and bounded (at most a few hundred ticks), so unbounded growth for the process lifetime is fine.

    S4-fixes H3: `get_or_compute` is called from FastAPI's threadpool, potentially concurrently for
    different ticks of the *same* run sharing one mutable `pandapowerNet` (`api/powerflow_glue.py`
    builds one network per run_id and reuses it). A plain check-then-set race would let two threads
    both find the key missing and both call `compute()` -- each of which clears/rebuilds the same
    net's load/sgen tables and calls `pp.runpp` -- concurrently on the same `pandapowerNet` object,
    which is not thread-safe and can corrupt or cross-contaminate results. `_lock` makes the whole
    check-and-compute-and-store atomic, so `compute()` (and therefore any solve against a shared
    network) never runs for two keys at once from this cache's perspective.
    """

    _results: dict[tuple[str, int], PowerflowResult] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def get_or_compute(
        self, run_id: str, tick: int, compute: Callable[[], PowerflowResult]
    ) -> PowerflowResult:
        key = (run_id, tick)
        with self._lock:
            if key not in self._results:
                self._results[key] = compute()
            return self._results[key]
