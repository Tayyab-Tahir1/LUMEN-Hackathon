import pytest

from lumen_sim.data.synth_loads import TierDemand
from lumen_sim.domain import FeederEdge, Tier
from lumen_sim.engine.islands import allocate_island, compute_islands

BALANCE_TOL = 1e-6


def edge(a, b, cap_kw=1000.0):
    return FeederEdge(a=a, b=b, cap_kw=cap_kw, energised=True)


def demand(**tiers) -> dict[Tier, TierDemand]:
    d = dict.fromkeys(Tier, TierDemand(0.0, 0.0))
    d.update(tiers)
    return d


def test_compute_islands_groups_connected_deenergised_cells():
    cells = frozenset({"a", "b", "c"})
    edges = (edge("a", "b"), edge("b", "c"))
    islands = compute_islands(cells, edges, energised_cells=frozenset(), damaged_edges=frozenset())
    assert islands == (frozenset({"a", "b", "c"}),)


def test_compute_islands_excludes_grid_energised_cells():
    cells = frozenset({"a", "b"})
    edges = (edge("a", "b"),)
    islands = compute_islands(cells, edges, energised_cells=frozenset({"a"}), damaged_edges=frozenset())
    assert islands == (frozenset({"b"}),)


def test_compute_islands_a_damaged_edge_splits_the_island():
    cells = frozenset({"a", "b", "c"})
    edges = (edge("a", "b"), edge("b", "c"))
    islands = compute_islands(
        cells, edges, energised_cells=frozenset(), damaged_edges=frozenset({frozenset({"b", "c"})})
    )
    assert frozenset({"a", "b"}) in islands
    assert frozenset({"c"}) in islands


def test_allocate_island_serves_neighbour_from_gensets_local_surplus():
    # hospital cell "h" has no genset; neighbour "g" has surplus genset capacity after its own
    # (zero) demand -- essential must flow across the edge to "h".
    cells = ["h", "g"]
    demand_by_cell = {"h": demand(**{Tier.T0: TierDemand(50.0, 0.0)}), "g": demand()}
    der_capacity_by_cell = {"g": 80.0}
    tree_edges = [("h", "g", 1000.0)]

    result = allocate_island(cells, demand_by_cell, der_capacity_by_cell, tree_edges)
    results = result.cell_results

    assert results["h"].dispatch_by_tier[Tier.T0].essential_served_kw == pytest.approx(50.0)
    assert results["h"].dispatch_by_tier[Tier.T0].essential_shed_kw == pytest.approx(0.0)


def test_allocate_island_never_served_when_the_only_edge_is_missing():
    cells = ["h", "g"]
    demand_by_cell = {"h": demand(**{Tier.T0: TierDemand(50.0, 0.0)}), "g": demand()}
    der_capacity_by_cell = {"g": 80.0}
    tree_edges: list = []  # edge damaged/removed -- no path from g to h

    result = allocate_island(cells, demand_by_cell, der_capacity_by_cell, tree_edges)
    results = result.cell_results

    assert results["h"].dispatch_by_tier[Tier.T0].essential_served_kw == 0.0
    assert results["h"].dispatch_by_tier[Tier.T0].essential_shed_kw == pytest.approx(50.0)


def test_allocate_island_caps_transfer_at_edge_capacity():
    cells = ["h", "g"]
    demand_by_cell = {"h": demand(**{Tier.T0: TierDemand(50.0, 0.0)}), "g": demand()}
    der_capacity_by_cell = {"g": 80.0}
    tree_edges = [("h", "g", 20.0)]  # edge can only carry 20kW, less than the 50kW needed

    result = allocate_island(cells, demand_by_cell, der_capacity_by_cell, tree_edges)
    results = result.cell_results

    assert results["h"].dispatch_by_tier[Tier.T0].essential_served_kw == pytest.approx(20.0)
    assert results["h"].dispatch_by_tier[Tier.T0].essential_shed_kw == pytest.approx(30.0)


def test_allocate_island_never_sheds_t0_while_der_capacity_remains_anywhere_in_island():
    cells = ["a", "b", "c"]
    demand_by_cell = {
        "a": demand(**{Tier.T0: TierDemand(30.0, 0.0)}),
        "b": demand(**{Tier.T1: TierDemand(0.0, 1000.0)}),
        "c": demand(),
    }
    der_capacity_by_cell = {"c": 100.0}
    tree_edges = [("a", "b", 1000.0), ("b", "c", 1000.0)]

    result = allocate_island(cells, demand_by_cell, der_capacity_by_cell, tree_edges)
    results = result.cell_results

    assert results["a"].dispatch_by_tier[Tier.T0].essential_shed_kw == 0.0
    assert results["a"].dispatch_by_tier[Tier.T0].essential_served_kw == pytest.approx(30.0)
    # "c" exports its full 100kW: 30 covers "a"'s T0 essential, the remaining 70 is never wasted
    # -- it flows on to "b"'s lower-priority T1 comfort instead of sitting idle.
    assert result.der_produced_by_cell["c"] == pytest.approx(100.0)


def test_allocate_island_preserves_energy_balance():
    cells = ["a", "b"]
    demand_by_cell = {
        "a": demand(**{Tier.T0: TierDemand(30.0, 20.0), Tier.T3: TierDemand(10.0, 40.0)}),
        "b": demand(**{Tier.T1: TierDemand(15.0, 5.0)}),
    }
    der_capacity_by_cell = {"a": 20.0, "b": 10.0}
    tree_edges = [("a", "b", 15.0)]

    result = allocate_island(cells, demand_by_cell, der_capacity_by_cell, tree_edges)
    results = result.cell_results

    for cell in cells:
        for tier in Tier:
            disp = results[cell].dispatch_by_tier[tier]
            d = demand_by_cell[cell][tier]
            assert disp.essential_served_kw + disp.essential_shed_kw == pytest.approx(
                d.essential_kw, abs=BALANCE_TOL
            )
            assert disp.comfort_served_kw + disp.comfort_shed_kw == pytest.approx(
                d.comfort_kw, abs=BALANCE_TOL
            )
    # total production across the island must equal total DER served across the island.
    total_der_served = sum(r.der_kw for r in results.values())
    assert sum(result.der_produced_by_cell.values()) == pytest.approx(total_der_served, abs=BALANCE_TOL)
