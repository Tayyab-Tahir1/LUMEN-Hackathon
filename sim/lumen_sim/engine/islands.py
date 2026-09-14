"""Feeder-graph islands: grid-down cells connected by undamaged edges pool DER across the island,
subject to each `FeederEdge.cap_kw`; a grid-up cell needs no pooling (it already has an effectively
unlimited supply) and is excluded from island computation entirely.

`allocate_island` is an **exact** tier-weighted dispatch, solved as one minimum-cost flow per island.
S2 routed surplus greedily along one spanning tree, which silently capped transfers at a single
path's bottleneck. A first S3 attempt ran one maximum-flow per (tier, phase) in priority order; that
is exact within a pass but not across passes -- an earlier pass picks an arbitrary saturating flow and
can occupy the one tie a later, higher-value load needed (measured on the Tallinn coldsnap: 36 kW of
T0 essential lost, T1 essential starved to 57 kW of 19,694). The joint formulation has no pass order
to get wrong: every (cell, tier, phase) load is a node that is either fed through the feeder graph
at zero cost or left unserved at a cost equal to its tier weight, so the minimum-cost flow is exactly
the maximum tier-weighted service the island's capacity and ties allow.

Weights mirror the MILP (`optim/problem.py`): essential at the tier weight, comfort at 10 % of it.
Supply and ties carry tiny tie-break costs (S3-fixes M6) -- storage before diesel, local supply
before imports, short routes before long -- so that among equally good dispatches the executor picks
the same producing assets tick after tick. They are four orders of magnitude below the cheapest
unserved cost (T4 comfort), so they never trade away load. Capacities are integer watts --
`networkx.network_simplex` requires integers, and a fractional
shortfall on a T0 load would start that tier's survival clock.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

import networkx as nx

from lumen_sim.data.synth_loads import TierDemand
from lumen_sim.domain import FeederEdge, Tier
from lumen_sim.engine.dispatch import CellDispatchResult, TierDispatch

_ZERO_DEMAND = TierDemand(0.0, 0.0)
_FLOW_SCALE = 1000  # kW -> integer W
_COST_SCALE = 1_000_000  # tier weight -> integer cost; T4 comfort (0.1 x 0.1) costs 10,000 per W
_EDGE_COST = 1  # per W per tie crossed
_SUPPLY_COST_BY_KIND = {"genset": 3, "storage": 2}  # per W drawn; other kinds cost 0
_COMFORT_WEIGHT_FRACTION = 0.1  # mirrors optim.problem.COMFORT_EPSILON (engine must not import optim)
_SNAP_TOL_KW = 1e-3  # residual need below one watt is served, not shed
_SOURCE = "__der_source__"
_SINK = "__load_sink__"
_SUPPLY = "__der_supply__"


@dataclass(frozen=True)
class IslandDispatchResult:
    """`der_produced_by_cell` is how much of each cell's *own* local DER capacity was actually
    drawn on this tick (self-service plus whatever it exported to a neighbour) -- distinct from
    `cell_results[cell].der_kw`, which is how much the cell *received* (self-service plus
    whatever it imported). The two differ exactly by each cell's net export/import. Genset fuel
    burn (M2) and storage SoC integration must key off *production*, not receipt.
    """

    cell_results: dict[str, CellDispatchResult]
    der_produced_by_cell: dict[str, float]
    der_produced_by_cell_kind: dict[tuple[str, str], float]


def compute_islands(
    cell_ids: frozenset[str],
    edges: tuple[FeederEdge, ...],
    energised_cells: frozenset[str],
    damaged_edges: frozenset[frozenset[str]],
) -> tuple[frozenset[str], ...]:
    """Connected components among grid-down cells, linked by undamaged edges.

    A single de-energised cell with no de-energised neighbour is still returned as its own
    singleton island (no pooling available, falls back to serving itself from local DER only).
    """
    de_energised = cell_ids - energised_cells
    graph = nx.Graph()
    graph.add_nodes_from(de_energised)
    for e in edges:
        if e.a in de_energised and e.b in de_energised and frozenset({e.a, e.b}) not in damaged_edges:
            graph.add_edge(e.a, e.b)
    return tuple(frozenset(c) for c in nx.connected_components(graph))


@dataclass(frozen=True)
class DispatchIsland:
    """A dispatch island: the de-energised cells that pool DER, plus the energised cells whose
    feeders carry that power between them. A transit cell's own load stays on the grid; it offers no
    DER to the island and draws none from it."""

    dark: frozenset[str]
    transit: frozenset[str]


def compute_dispatch_islands(
    cell_ids: frozenset[str],
    edges: tuple[FeederEdge, ...],
    dark_cells: frozenset[str],
    damaged_edges: frozenset[frozenset[str]],
) -> tuple[DispatchIsland, ...]:
    """Components of the undamaged feeder graph over *all* cells, keeping those with a dark cell.

    Unlike `compute_islands` (the informational S2 view in `SimState.islands`), energised cells stay
    in the graph as transit buses. A restored cell between two dark ones therefore no longer severs
    them -- the S2 simplification that cut hospital survival at 34 h in the coldsnap replay. It
    matches the MILP, which already plans back-feed through energised cells.
    """
    graph = nx.Graph()
    graph.add_nodes_from(cell_ids)
    for e in edges:
        if e.a in cell_ids and e.b in cell_ids and frozenset({e.a, e.b}) not in damaged_edges:
            graph.add_edge(e.a, e.b)
    islands = []
    for component in nx.connected_components(graph):
        dark = frozenset(component) & dark_cells
        if dark:
            islands.append(DispatchIsland(dark=dark, transit=frozenset(component) - dark))
    return tuple(sorted(islands, key=lambda island: sorted(island.dark)))


@dataclass(frozen=True)
class DistrictIsland:
    """One district's share of a `DispatchIsland`, from `report_islands_by_district`.

    `transit` is this district's *own* transit cells -- what `IslandRecord.transit_cell_ids` reports,
    kept district-local so the console never shows a foreign district's cell in this slice's row.
    `reach_transit` is the *parent* `DispatchIsland`'s full transit set, across every district it
    touches -- carried through only so anchor selection (docs/ENGINE.md's anchor rule, S6 fix #12)
    can tell that a slice with no local transit tie is still electrically grid-formed when the
    parent island reaches the live grid through a *neighbouring* district's transit cell, rather than
    reporting it as a local genset/battery or "unformed"."""

    dark: frozenset[str]
    transit: frozenset[str]
    reach_transit: frozenset[str]


def report_islands_by_district(
    islands: tuple[DispatchIsland, ...], cell_district_id: Mapping[str, str],
) -> tuple[DistrictIsland, ...]:
    """Reporting-only split of each dispatch island into one sub-island per district it touches
    (docs/ENGINE.md's island-reporting rule).

    `compute_dispatch_islands`'s raw feeder-graph component is correct for `allocate_island` -- the
    exact min-cost flow must see the whole component to share capacity-limited ties across arbitrary
    distance (the S2 hospital-survival fix, see that function's docstring). But once enough of the
    city is dark at once, that component can legitimately span most of it: the Tallinn twin's 432
    feeder edges already form only two components (116 + 3 cells) before any hazard is even applied,
    because 110 of them cross district boundaries. Reporting that as "one island" is not what the
    console/pitch means by the word -- each district runs its own MV ring (docs/MODEL.md powerflow)
    and typically its own grid-forming genset/battery, so this regroups by district for `IslandRecord`
    rows only: the served/shed kW per cell is unchanged, only how islands are labelled and counted.
    A single-district island (the common case once the hazard is localised) passes through untouched.

    A cell missing from `cell_district_id` groups as its own singleton "district" keyed by its own
    id, rather than raising `KeyError` -- reported standalone instead of crashing the whole tick
    (S6 fix #11: this lookup and the transit-side one below must fail the same tolerant way).
    """
    rows = []
    for island in islands:
        dark_by_district: dict[str, set[str]] = {}
        for cell_id in island.dark:
            district_id = cell_district_id.get(cell_id, cell_id)
            dark_by_district.setdefault(district_id, set()).add(cell_id)
        if len(dark_by_district) <= 1:
            rows.append(DistrictIsland(
                dark=island.dark, transit=island.transit, reach_transit=island.transit,
            ))
            continue
        for district_id, dark_cells in dark_by_district.items():
            transit_here = frozenset(
                t for t in island.transit if cell_district_id.get(t, t) == district_id
            )
            rows.append(DistrictIsland(
                dark=frozenset(dark_cells), transit=transit_here, reach_transit=island.transit,
            ))
    return tuple(sorted(rows, key=lambda island: sorted(island.dark)))


def island_edges(
    island_cells: list[str],
    edges: tuple[FeederEdge, ...],
    damaged_edges: frozenset[frozenset[str]] = frozenset(),
) -> list[tuple[str, str, float]]:
    """Every usable feeder tie inside the island, as (a, b, cap_kw) with parallel ties merged.

    Damaged ties are dropped here as well as in `compute_islands`: two cells can sit in the same
    island via another route while the tie between them is out, and that tie must still carry
    nothing.
    """
    island_set = set(island_cells)
    capacity_by_pair: dict[tuple[str, str], float] = {}
    for e in edges:
        if e.a not in island_set or e.b not in island_set or e.a == e.b:
            continue
        if frozenset({e.a, e.b}) in damaged_edges:
            continue
        key = (e.a, e.b) if e.a <= e.b else (e.b, e.a)
        capacity_by_pair[key] = capacity_by_pair.get(key, 0.0) + e.cap_kw
    return [(a, b, cap) for (a, b), cap in sorted(capacity_by_pair.items())]


def _empty_dispatch(demand_by_cell: dict[str, dict[Tier, TierDemand]]) -> dict[str, dict[Tier, list[float]]]:
    # per cell -> per tier -> [essential_served, comfort_served] accumulator
    return {cell: {tier: [0.0, 0.0] for tier in Tier} for cell in demand_by_cell}


def _unserved_cost(tier: Tier, phase_index: int) -> int:
    fraction = 1.0 if phase_index == 0 else _COMFORT_WEIGHT_FRACTION
    return max(1, round(tier.weight * fraction * _COST_SCALE))


def _solve_island_flow(
    cells: list[str],
    demand_by_cell: dict[str, dict[Tier, TierDemand]],
    der_capacity_by_cell: Mapping[str, float | Mapping[str, float]],
    edges: list[tuple[str, str, float]],
    transit_cells: frozenset[str],
) -> tuple[dict[tuple[str, Tier, int], float], dict[tuple[str, str], float]]:
    """Returns (kW served per (cell, tier, phase), kW drawn from each (cell, source kind)).

    A cell's capacity is either one number (kind "") or kW per source kind; each kind enters through
    its own supply node, priced by `_SUPPLY_COST_BY_KIND`.

    Network: the source supplies the island's total demand. It reaches each load node either
    through a cell's local capacity and the feeder ties (cost 0), or directly through an
    "unserved" arc priced at the load's tier weight. Each load node passes exactly its demand to
    the sink, so served + unserved = demand everywhere and minimising cost maximises weighted service.
    """
    graph = nx.DiGraph()
    total = 0
    for cell in cells:
        if cell in transit_cells:
            continue
        for kind, kw in _capacities(der_capacity_by_cell.get(cell, 0.0)).items():
            capacity = math.floor(kw * _FLOW_SCALE)
            if capacity > 0:
                supply = (_SUPPLY, cell, kind)
                graph.add_edge(_SOURCE, supply, capacity=capacity, weight=_SUPPLY_COST_BY_KIND.get(kind, 0))
                graph.add_edge(supply, cell, capacity=capacity, weight=0)
        for tier in Tier:
            demand = demand_by_cell[cell].get(tier, _ZERO_DEMAND)
            for phase_index, kw in enumerate((demand.essential_kw, demand.comfort_kw)):
                quantity = math.ceil(kw * _FLOW_SCALE)
                if quantity <= 0:
                    continue
                load = (cell, tier, phase_index)
                total += quantity
                graph.add_edge(cell, load, capacity=quantity, weight=0)
                graph.add_edge(_SOURCE, load, capacity=quantity, weight=_unserved_cost(tier, phase_index))
                graph.add_edge(load, _SINK, capacity=quantity, weight=0)
    if total == 0:
        return {}, {}
    for a, b, cap_kw in edges:
        capacity = math.floor(cap_kw * _FLOW_SCALE)
        if capacity > 0:
            graph.add_edge(a, b, capacity=capacity, weight=_EDGE_COST)
            graph.add_edge(b, a, capacity=capacity, weight=_EDGE_COST)
    graph.add_node(_SOURCE, demand=-total)
    graph.add_node(_SINK, demand=total)

    _, flow = nx.network_simplex(graph)
    served: dict[tuple[str, Tier, int], float] = {}
    for cell in cells:
        for target, amount in flow.get(cell, {}).items():
            if isinstance(target, tuple):
                served[target] = amount / _FLOW_SCALE
    produced = {
        (target[1], target[2]): amount / _FLOW_SCALE
        for target, amount in flow[_SOURCE].items()
        if target[0] == _SUPPLY and amount > 0
    }
    return served, produced


def _capacities(value: float | Mapping[str, float]) -> Mapping[str, float]:
    return value if isinstance(value, Mapping) else {"": value}


def _snap(served_kw: float, demand_kw: float) -> float:
    """Clamps a served amount into [0, demand], treating a sub-watt residual as fully served."""
    if demand_kw - served_kw < _SNAP_TOL_KW:
        return demand_kw
    return max(0.0, served_kw)


def allocate_island(
    cells: list[str],
    demand_by_cell: dict[str, dict[Tier, TierDemand]],
    der_capacity_by_cell: Mapping[str, float | Mapping[str, float]],
    edges: list[tuple[str, str, float]],
    transit_cells: frozenset[str] = frozenset(),
) -> IslandDispatchResult:
    """Exact tier-weighted dispatch for one island (see the module docstring).

    `edges` are the island's usable ties as (a, b, cap_kw) triples -- see `island_edges`.
    `transit_cells` carry flow but have no load or DER in the island and get no result.
    """
    flows, produced = _solve_island_flow(
        cells, demand_by_cell, der_capacity_by_cell, edges, transit_cells
    )
    served = _empty_dispatch(demand_by_cell)
    for (cell, tier, phase_index), kw in flows.items():
        served[cell][tier][phase_index] = kw

    results: dict[str, CellDispatchResult] = {}
    for cell in cells:
        if cell in transit_cells:
            continue
        dispatch_by_tier = {}
        for tier in Tier:
            d = demand_by_cell[cell].get(tier, _ZERO_DEMAND)
            e_served = _snap(served[cell][tier][0], d.essential_kw)
            c_served = _snap(served[cell][tier][1], d.comfort_kw)
            dispatch_by_tier[tier] = TierDispatch(
                e_served, d.essential_kw - e_served, c_served, d.comfort_kw - c_served
            )
        der_kw = sum(t.served_kw for t in dispatch_by_tier.values())
        results[cell] = CellDispatchResult(dispatch_by_tier, grid_kw=0.0, der_kw=der_kw)

    der_produced_by_cell = dict.fromkeys((c for c in cells if c not in transit_cells), 0.0)
    for (cell, _kind), kw in produced.items():
        der_produced_by_cell[cell] += kw
    return IslandDispatchResult(results, der_produced_by_cell, produced)
