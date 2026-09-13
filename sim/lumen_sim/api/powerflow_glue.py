"""Turns one run's `TickRecord` into `powerflow.validate_dispatch` inputs and caches the result
per `(run_id, tick)` -- the run's `PowerNetwork` is built once (on first request) and reused.
"""

from __future__ import annotations

import threading

from lumen_sim.domain import City
from lumen_sim.engine.records import TickRecord
from lumen_sim.powerflow.network import PowerNetwork, build_city_network
from lumen_sim.powerflow.validate import PowerflowCache, PowerflowResult, validate_dispatch

_networks: dict[str, PowerNetwork] = {}
_cache = PowerflowCache()
_lock = threading.Lock()


def _network_for_city(run_id: str, city: City) -> PowerNetwork:
    with _lock:
        net = _networks.get(run_id)
        if net is None:
            net = build_city_network(city)
            _networks[run_id] = net
        return net


def cell_loads_kw(tick: TickRecord) -> dict[str, float]:
    """Served kW (essential + comfort) per cell, summed across tiers -- what the powerflow toy
    validates is the load actually dispatched, not raw demand."""
    totals: dict[str, float] = {}
    for row in tick.cells:
        totals[row.cell_id] = totals.get(row.cell_id, 0.0) + row.essential_served_kw + row.comfort_served_kw
    return totals


def asset_injections_kw(tick: TickRecord) -> dict[str, tuple[str, float]]:
    """asset_id -> (cell_id, produced kW), from `TickRecord.der`, for every asset that produced
    power this tick."""
    return {
        asset.asset_id: (asset.cell_id, asset.produced_kw)
        for asset in tick.der
        if asset.produced_kw > 0
    }


def validate_run_tick(run_id: str, city: City, tick: TickRecord) -> PowerflowResult:
    network = _network_for_city(run_id, city)

    def compute() -> PowerflowResult:
        return validate_dispatch(
            network.net, network.lv_bus_by_cell, cell_loads_kw(tick), asset_injections_kw(tick),
        )

    return _cache.get_or_compute(run_id, tick.tick, compute)
