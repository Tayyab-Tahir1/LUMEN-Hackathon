"""Synthetic MV/LV feeder construction: one MV ring per district, one LV bus per cell.

Known simplification: this network is built purely from `Cell.centroid_lat/lon` and
`District.cell_ids` -- it does not reproduce the resilience-cell `FeederEdge` graph the dispatch
engine (`docs/ENGINE.md`) actually routes power over. It exists only to sanity-check whether a
tick's *already-decided* served kW and DER injections are physically plausible (voltage/thermal
limits), not to redo the engine's dispatch decision. Cells within a district are chained onto the
MV ring in id order (deterministic, not a real GIS routing); the ring's last tie line is left
normally open, as a real MV ring is operated, so the network stays radial for the load flow.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime
from math import asin, cos, radians, sin, sqrt

import pandapower as pp

from lumen_sim.data.synth_loads import cell_demand_kw
from lumen_sim.domain import Cell, City, District, Site

# 20 kV, not the (also real, but lower-power) 10 kV Elektrilevi zone: at fixed transported power,
# voltage drop in volts scales as 1/V_base and as a *percentage* of that (also doubled) base it
# scales as 1/V_base^2, so this halves current and quarters percentage drop versus 10 kV -- needed
# because a 9+ cell radial MV chain under cold-snap peak demand otherwise pushes the tail cells
# below 0.9 p.u. even on a fully energised, non-outage tick (found while fixing the S4-fixes
# review's lviv_strike non-convergence: fixing convergence surfaced this as the next real limit).
MV_KV = 20.0
LV_KV = 0.4
MV_SLACK_VM_PU = 1.0
# Coincident or very close centroids would otherwise create a zero-length (zero-impedance) line.
MIN_LINE_KM = 0.05
_EARTH_RADIUS_KM = 6371.0

# Base per-cell/per-district equipment: pandapower's own "0.4 MVA 10/0.4 kV" trafo and
# "NA2XS2Y 1x150 RM/25 6/10 kV" MV cable types, read once via `pp.load_std_type` during
# development. A resilience cell's real peak demand (a few kW to tens of MW -- a cell is a GIS
# aggregate, not one physical substation) routinely exceeds what a single real LV distribution
# transformer or one MV feeder cable carries. The first fix attempted (dividing the base type's
# per-unit impedance/rescaling `sn_mva` continuously by the required capacity) drove some elements'
# *absolute* impedance toward zero -- confirmed via `pandapower.diagnostic`'s
# "impedance_values_close_to_zero" -- which leaves the Newton-Raphson Jacobian ill-conditioned
# (this reproduced the exact non-convergence the S4-fixes review reported on `lviv_strike`). The
# fix that is actually numerically robust: never touch any single element's impedance -- add
# **parallel** copies of the base type instead (`parallel=N` on `create_line_from_parameters`/
# `create_transformer_from_parameters`), exactly how a real utility adds capacity (a second
# transformer bank, a second feeder cable). Every individual element keeps the base type's
# well-conditioned per-unit impedance; only the equivalent capacity/ampacity scales with N.
_BASE_TRAFO_SN_MVA = 0.4
_BASE_TRAFO_VK_PERCENT = 4.0
_BASE_TRAFO_VKR_PERCENT = 1.325
_BASE_TRAFO_PFE_KW = 0.95
_BASE_TRAFO_I0_PERCENT = 0.2375
_BASE_MV_R_OHM_PER_KM = 0.206
_BASE_MV_X_OHM_PER_KM = 0.11
_BASE_MV_C_NF_PER_KM = 360.0
_BASE_MV_MAX_I_KA = 0.315
# Headroom so a cell/district actually dispatched at its estimated peak lands near 1/_HEADROOM
# (~67%) loading, matching the S4-fixes review's "< 80% under a healthy dispatch" target, while an
# above-peak dispatch (e.g. coordinated-island pooling) can still show up as a real violation.
_HEADROOM = 1.5
_SQRT3 = 3**0.5
# Even with parallel scaling kept numerically safe, a cell peaking in the tens of MW would need
# dozens of parallel LV distribution transformers to model literally -- nobody builds that; a real
# utility connects a load this size directly at MV. Cells above this threshold skip the LV
# step-down entirely and their load/DER attach straight to the MV bus (`lv_bus_by_cell` still has
# an entry for them, aliasing the MV bus, so callers need no special case).
MV_DIRECT_CONNECT_KW = 1000.0
# Reference point for `estimate_cell_peak_kw`: the coldest scenario temperature across every
# library preset, at a fixed representative hour -- matches `scenarios.run_compare.citywide_demand_kw`'s
# convention of a fixed reference time, just per-cell instead of city-wide.
REFERENCE_PEAK_TEMP_C = -25.0
REFERENCE_PEAK_TIME = datetime(2026, 1, 15, 8, 0)


def estimate_cell_peak_kw(
    city: City,
    *,
    reference_temp_c: float = REFERENCE_PEAK_TEMP_C,
    reference_time: datetime = REFERENCE_PEAK_TIME,
) -> dict[str, float]:
    """Each cell's total (essential + comfort) demand at a fixed cold reference point -- used only
    to size the synthetic network's equipment, never fed into the dispatch engine itself."""
    sites_by_cell: dict[str, list[Site]] = {}
    for site in city.sites:
        sites_by_cell.setdefault(site.cell_id, []).append(site)
    return {
        cell.id: sum(
            d.total_kw
            for d in cell_demand_kw(
                cell, sites_by_cell.get(cell.id, ()), reference_time, reference_temp_c, city.id
            ).values()
        )
        for cell in city.cells
    }


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance between two lat/lon points, in km."""
    phi1, phi2 = radians(lat1), radians(lat2)
    dphi = radians(lat2 - lat1)
    dlambda = radians(lon2 - lon1)
    a = sin(dphi / 2) ** 2 + cos(phi1) * cos(phi2) * sin(dlambda / 2) ** 2
    return 2 * _EARTH_RADIUS_KM * asin(sqrt(a))


@dataclass(frozen=True)
class PowerNetwork:
    """A built pandapower network plus the cell -> bus lookups `validate_dispatch` needs."""

    net: pp.pandapowerNet
    lv_bus_by_cell: dict[str, int] = field(default_factory=dict)
    mv_bus_by_cell: dict[str, int] = field(default_factory=dict)


def _trafo_parallel_count(cell_peak_kw: float) -> int:
    """How many base-size (0.4 MVA) trafos in parallel a cell's own peak demand needs."""
    return max(1, math.ceil(cell_peak_kw / 1000.0 * _HEADROOM / _BASE_TRAFO_SN_MVA))


def _mv_parallel_count(district_peak_kw: float) -> int:
    """How many base-size MV cables in parallel a district's ring needs to carry its own peak."""
    required_ka = (district_peak_kw / 1000.0 * _HEADROOM) / (_SQRT3 * MV_KV)
    return max(1, math.ceil(required_ka / _BASE_MV_MAX_I_KA))


def _add_district_ring(
    net: pp.pandapowerNet, district: District, cells: list[Cell], cell_peak_kw: dict[str, float]
) -> tuple[dict[str, int], dict[str, int]]:
    """Adds one district's MV slack, MV ring buses/lines, LV buses and trafos to `net` in place.

    `cell_peak_kw` (from `estimate_cell_peak_kw`, or `{}` for the original small-toy sizing) sets
    each cell's trafo rating and the whole district's MV ring ampacity -- see the module docstring.
    """
    ordered = sorted(cells, key=lambda c: c.id)
    district_peak_kw = sum(cell_peak_kw.get(c.id, 0.0) for c in ordered)
    mv_parallel = _mv_parallel_count(district_peak_kw)
    mv_slack = pp.create_bus(net, vn_kv=MV_KV, name=f"{district.id}-mv-slack")
    pp.create_ext_grid(net, bus=mv_slack, vm_pu=MV_SLACK_VM_PU, name=f"{district.id}-source")

    mv_bus_by_cell: dict[str, int] = {}
    lv_bus_by_cell: dict[str, int] = {}
    prev_bus = mv_slack
    prev_lat, prev_lon = None, None
    first_mv_bus = None

    for cell in ordered:
        mv_bus = pp.create_bus(net, vn_kv=MV_KV, name=f"mv-{cell.id}")
        mv_bus_by_cell[cell.id] = mv_bus
        if first_mv_bus is None:
            first_mv_bus = mv_bus
        length_km = MIN_LINE_KM
        if prev_lat is not None:
            length_km = max(
                MIN_LINE_KM, haversine_km(prev_lat, prev_lon, cell.centroid_lat, cell.centroid_lon)
            )
        pp.create_line_from_parameters(
            net, from_bus=prev_bus, to_bus=mv_bus, length_km=length_km,
            r_ohm_per_km=_BASE_MV_R_OHM_PER_KM, x_ohm_per_km=_BASE_MV_X_OHM_PER_KM,
            c_nf_per_km=_BASE_MV_C_NF_PER_KM, max_i_ka=_BASE_MV_MAX_I_KA, parallel=mv_parallel,
            name=f"mv-ring-{district.id}-{cell.id}",
        )

        peak_kw = cell_peak_kw.get(cell.id, 0.0)
        if peak_kw > MV_DIRECT_CONNECT_KW:
            # Too large for a plausible LV consumer -- connect directly at MV (see module docstring).
            lv_bus_by_cell[cell.id] = mv_bus
        else:
            lv_bus = pp.create_bus(net, vn_kv=LV_KV, name=f"lv-{cell.id}")
            lv_bus_by_cell[cell.id] = lv_bus
            pp.create_transformer_from_parameters(
                net, hv_bus=mv_bus, lv_bus=lv_bus, sn_mva=_BASE_TRAFO_SN_MVA, vn_hv_kv=MV_KV, vn_lv_kv=LV_KV,
                vk_percent=_BASE_TRAFO_VK_PERCENT, vkr_percent=_BASE_TRAFO_VKR_PERCENT,
                pfe_kw=_BASE_TRAFO_PFE_KW, i0_percent=_BASE_TRAFO_I0_PERCENT,
                parallel=_trafo_parallel_count(peak_kw), name=f"trafo-{cell.id}",
            )

        prev_bus, prev_lat, prev_lon = mv_bus, cell.centroid_lat, cell.centroid_lon

    if len(ordered) >= 2:
        # Ring tie: normally open, matching how a real MV ring is operated (one open point).
        last_cell = ordered[-1]
        length_km = max(MIN_LINE_KM, haversine_km(
            ordered[-1].centroid_lat, ordered[-1].centroid_lon,
            ordered[0].centroid_lat, ordered[0].centroid_lon,
        ))
        pp.create_line_from_parameters(
            net, from_bus=prev_bus, to_bus=first_mv_bus, length_km=length_km,
            r_ohm_per_km=_BASE_MV_R_OHM_PER_KM, x_ohm_per_km=_BASE_MV_X_OHM_PER_KM,
            c_nf_per_km=_BASE_MV_C_NF_PER_KM, max_i_ka=_BASE_MV_MAX_I_KA, parallel=mv_parallel,
            name=f"mv-ring-tie-{district.id}-{last_cell.id}", in_service=False,
        )

    return lv_bus_by_cell, mv_bus_by_cell


def build_district_network(
    district: District, cells: list[Cell], cell_peak_kw: dict[str, float] | None = None
) -> PowerNetwork:
    """One district's MV ring + LV buses. `cells` should already be filtered to this district.

    `cell_peak_kw` defaults to `{}` (every cell/district falls back to the small base equipment
    sizes -- what the existing toy tests exercise); pass `estimate_cell_peak_kw(city)` for a real
    city so equipment is sized to what the city actually dispatches.
    """
    net = pp.create_empty_network(name=district.id)
    lv_bus_by_cell, mv_bus_by_cell = _add_district_ring(net, district, cells, cell_peak_kw or {})
    return PowerNetwork(net=net, lv_bus_by_cell=lv_bus_by_cell, mv_bus_by_cell=mv_bus_by_cell)


def build_city_network(city: City, cell_peak_kw: dict[str, float] | None = None) -> PowerNetwork:
    """Every district's ring in one shared network (one `ext_grid` slack per district -- this is
    a physics sanity-check network, not the engine's single-feeder-graph model, so multiple
    independent sources are fine).

    `cell_peak_kw` defaults to `estimate_cell_peak_kw(city)` so a real city's network is always
    sized to what it will actually be asked to carry; pass `{}` explicitly for the old small-toy
    sizing.
    """
    net = pp.create_empty_network(name=city.id)
    peaks = estimate_cell_peak_kw(city) if cell_peak_kw is None else cell_peak_kw
    cells_by_district: dict[str, list[Cell]] = {}
    for cell in city.cells:
        cells_by_district.setdefault(cell.district_id, []).append(cell)

    lv_bus_by_cell: dict[str, int] = {}
    mv_bus_by_cell: dict[str, int] = {}
    for district in sorted(city.districts, key=lambda d: d.id):
        district_cells = cells_by_district.get(district.id, [])
        if not district_cells:
            continue
        lv, mv = _add_district_ring(net, district, district_cells, peaks)
        lv_bus_by_cell.update(lv)
        mv_bus_by_cell.update(mv)

    return PowerNetwork(net=net, lv_bus_by_cell=lv_bus_by_cell, mv_bus_by_cell=mv_bus_by_cell)
