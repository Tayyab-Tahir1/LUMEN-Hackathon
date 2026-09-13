"""Model structure shared by the MILP build: stable variable names, merged feeder ties, and the
grid-forming island topology. Split out of `model.py` to keep that module to the formulation itself.
"""

from __future__ import annotations

import re
import zlib
from dataclasses import dataclass

import networkx as nx

from lumen_sim.optim.problem import OptimProblem


def sid(value: str) -> str:
    """A variable-name-safe token for an id: its sanitised text plus a CRC of the original, so ids
    that sanitise alike ("a-b", "a_b") still get distinct names."""
    return f"{re.sub(r'[^A-Za-z0-9]', '_', value)[:32]}_{zlib.crc32(value.encode()):08x}"


@dataclass(frozen=True)
class Tie:
    """Parallel feeder edges between one pair of cells, merged into one flow variable."""

    a: str
    b: str
    cap_kw: tuple[float, ...]  # usable capacity per tick, summed over the parallel edges


def merge_ties(problem: OptimProblem) -> list[Tie]:
    """One flow variable per cell pair. Each `EdgeSpec` used to get its own variable under the same
    `(a, b)` key, so a second parallel edge silently replaced the first in the balance rows."""
    caps: dict[tuple[str, str], list[float]] = {}
    for edge in problem.edges:
        if edge.a == edge.b:
            continue
        key = (edge.a, edge.b) if (edge.b, edge.a) not in caps else (edge.b, edge.a)
        per_tick = caps.setdefault(key, [0.0] * problem.n_ticks)
        for tick in range(problem.n_ticks):
            if edge.usable[tick]:
                per_tick[tick] += edge.cap_kw
    return [Tie(a, b, tuple(cap)) for (a, b), cap in caps.items()]


def grid_forming_islands(problem: OptimProblem, tick: int) -> tuple[frozenset[str], ...]:
    """De-energised cell groups that must form their own reference at `tick`.

    Connected components of de-energised cells over usable feeder edges, minus any component with
    a usable edge to an energised cell -- that component is back-fed from a live feeder, which is
    itself grid-forming, so the constraint does not apply to it.
    """
    energised = problem.energised_at(tick)
    dark = [c for c in problem.cells if c not in energised]
    graph = nx.Graph()
    graph.add_nodes_from(dark)
    backfed: set[str] = set()
    for edge in problem.edges:
        if not edge.usable[tick]:
            continue
        a_dark, b_dark = edge.a not in energised, edge.b not in energised
        if a_dark and b_dark:
            graph.add_edge(edge.a, edge.b)
        elif a_dark:
            backfed.add(edge.a)
        elif b_dark:
            backfed.add(edge.b)
    return tuple(
        frozenset(component)
        for component in nx.connected_components(graph)
        if not (component & backfed)
    )
