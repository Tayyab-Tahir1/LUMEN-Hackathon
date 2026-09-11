"""Feeder-graph islands (S2-fixes C1): grid-down cells connected by undamaged edges can pool DER
across the island, subject to each `FeederEdge.cap_kw`; a grid-up cell needs no pooling (it
already has an effectively unlimited supply) and is excluded from island computation entirely.

`allocate_island` is a simple greedy tree-flow, not an exact max-flow/LP: each cell serves its own
demand from its own local DER first (M1 -- a genset's output binds to its own site before any
surplus joins the island pool), then remaining surplus is routed to remaining deficit along the
island's spanning tree, one unique (tree) path per source/sink pair, capped by the *remaining*
capacity of every edge on that path. This is documented as a simplification -- the S3 MILP solves
the general multi-commodity flow exactly.
"""

from __future__ import annotations

from dataclasses import dataclass

import networkx as nx

from lumen_sim.data.synth_loads import TierDemand
from lumen_sim.domain import FeederEdge, Tier
from lumen_sim.engine.dispatch import CellDispatchResult, TierDispatch

_PRIORITY_ORDER: tuple[Tier, ...] = tuple(sorted(Tier, key=lambda t: -t.weight))
_ZERO_DEMAND = TierDemand(0.0, 0.0)


@dataclass(frozen=True)
class IslandDispatchResult:
    """`der_produced_by_cell` is how much of each cell's *own* local DER capacity was actually
    drawn on this tick (self-service plus whatever it exported to a neighbour) -- distinct from
    `cell_results[cell].der_kw`, which is how much the cell *received* (self-service plus
    whatever it imported). The two differ exactly by each cell's net export/import. Genset fuel
    burn (M2) must key off *production*, not receipt.
    """

    cell_results: dict[str, CellDispatchResult]
    der_produced_by_cell: dict[str, float]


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


def spanning_tree_edges(
    island_cells: list[str], edges: tuple[FeederEdge, ...]
) -> list[tuple[str, str, float]]:
    """A deterministic BFS spanning tree of `island_cells`, as (a, b, cap_kw) triples."""
    graph = nx.Graph()
    graph.add_nodes_from(island_cells)
    island_set = set(island_cells)
    for e in edges:
        if e.a in island_set and e.b in island_set:
            graph.add_edge(e.a, e.b, cap_kw=e.cap_kw)
    tree = nx.minimum_spanning_tree(graph, weight=None)  # any spanning tree; unweighted is fine
    return [(a, b, tree.edges[a, b]["cap_kw"]) for a, b in tree.edges]


def _empty_dispatch(demand_by_cell: dict[str, dict[Tier, TierDemand]]) -> dict[str, dict[Tier, list[float]]]:
    # per cell -> per tier -> [essential_served, comfort_served] accumulator
    return {
        cell: {tier: [0.0, 0.0] for tier in Tier} for cell in demand_by_cell
    }


def allocate_island(
    cells: list[str],
    demand_by_cell: dict[str, dict[Tier, TierDemand]],
    der_capacity_by_cell: dict[str, float],
    tree_edges: list[tuple[str, str, float]],
) -> IslandDispatchResult:
    """Two-phase (essential, then comfort), tier-priority-order, tree-flow dispatch for one island."""
    graph = nx.Graph()
    graph.add_nodes_from(cells)
    for a, b, cap in tree_edges:
        graph.add_edge(a, b, remaining_kw=cap)

    initial_local_capacity = {cell: der_capacity_by_cell.get(cell, 0.0) for cell in cells}
    remaining_local_capacity = dict(initial_local_capacity)
    served = _empty_dispatch(demand_by_cell)

    for tier in _PRIORITY_ORDER:
        for phase_index, phase in enumerate(("essential", "comfort")):
            need = {
                cell: getattr(demand_by_cell[cell].get(tier, _ZERO_DEMAND), f"{phase}_kw")
                for cell in cells
            }
            # 1. local self-service
            for cell in cells:
                local = min(need[cell], remaining_local_capacity[cell])
                served[cell][tier][phase_index] += local
                need[cell] -= local
                remaining_local_capacity[cell] -= local
            # 2. route remaining surplus to remaining deficit via unique tree paths
            for deficit_cell in sorted(c for c in cells if need[c] > 1e-9):
                for surplus_cell in sorted(c for c in cells if remaining_local_capacity[c] > 1e-9):
                    if need[deficit_cell] <= 1e-9:
                        break
                    if remaining_local_capacity[surplus_cell] <= 1e-9:
                        continue
                    if surplus_cell == deficit_cell or not nx.has_path(graph, surplus_cell, deficit_cell):
                        continue
                    path = nx.shortest_path(graph, surplus_cell, deficit_cell)
                    path_edges = list(zip(path, path[1:], strict=False))
                    bottleneck = min(graph.edges[e]["remaining_kw"] for e in path_edges)
                    flow = min(need[deficit_cell], remaining_local_capacity[surplus_cell], bottleneck)
                    if flow <= 0:
                        continue
                    served[deficit_cell][tier][phase_index] += flow
                    need[deficit_cell] -= flow
                    remaining_local_capacity[surplus_cell] -= flow
                    for e in path_edges:
                        graph.edges[e]["remaining_kw"] -= flow

    results: dict[str, CellDispatchResult] = {}
    for cell in cells:
        dispatch_by_tier = {}
        for tier in Tier:
            d = demand_by_cell[cell].get(tier, _ZERO_DEMAND)
            e_served, c_served = served[cell][tier]
            dispatch_by_tier[tier] = TierDispatch(
                e_served, d.essential_kw - e_served, c_served, d.comfort_kw - c_served
            )
        der_kw = sum(t.served_kw for t in dispatch_by_tier.values())
        results[cell] = CellDispatchResult(dispatch_by_tier, grid_kw=0.0, der_kw=der_kw)

    der_produced_by_cell = {
        cell: initial_local_capacity[cell] - remaining_local_capacity[cell] for cell in cells
    }
    return IslandDispatchResult(results, der_produced_by_cell)
