import pytest

from lumen_sim.data.synth_loads import TierDemand
from lumen_sim.domain import Tier
from lumen_sim.engine.dispatch import allocate_cell, allocate_cell_partial_grid

BALANCE_TOL = 1e-6


def demand(
    t0d=(0.0, 0.0), t0=(0.0, 0.0), t1=(0.0, 0.0), t2=(0.0, 0.0), t3=(0.0, 0.0), t4=(0.0, 0.0)
) -> dict[Tier, TierDemand]:
    return {
        Tier.T0D: TierDemand(*t0d), Tier.T0: TierDemand(*t0), Tier.T1: TierDemand(*t1),
        Tier.T2: TierDemand(*t2), Tier.T3: TierDemand(*t3), Tier.T4: TierDemand(*t4),
    }


def total_served(result) -> float:
    return sum(d.essential_served_kw + d.comfort_served_kw for d in result.dispatch_by_tier.values())


def test_grid_available_serves_all_demand_no_shed():
    result = allocate_cell(demand(t0=(40, 10), t3=(20, 80)), grid_available=True, der_capacity_kw=0.0)
    t0 = result.dispatch_by_tier[Tier.T0]
    t3 = result.dispatch_by_tier[Tier.T3]
    assert t0.essential_served_kw == 40 and t0.comfort_served_kw == 10
    assert t3.essential_served_kw == 20 and t3.comfort_served_kw == 80
    assert all(d.essential_shed_kw == 0 and d.comfort_shed_kw == 0 for d in result.dispatch_by_tier.values())
    assert result.grid_kw == pytest.approx(150.0)
    assert result.der_kw == pytest.approx(0.0)


def test_energy_balance_holds_per_cell_per_tick_grid_and_der_cases():
    for grid_available, der_capacity in [(True, 0.0), (False, 30.0), (False, 500.0), (False, 0.0)]:
        d = demand(t0d=(5, 5), t0=(20, 20), t1=(30, 30), t2=(10, 10), t3=(40, 40), t4=(5, 10))
        result = allocate_cell(d, grid_available=grid_available, der_capacity_kw=der_capacity)
        for tier in Tier:
            disp = result.dispatch_by_tier[tier]
            assert disp.essential_served_kw + disp.essential_shed_kw == pytest.approx(
                d[tier].essential_kw, abs=BALANCE_TOL
            )
            assert disp.comfort_served_kw + disp.comfort_shed_kw == pytest.approx(
                d[tier].comfort_kw, abs=BALANCE_TOL
            )
        assert result.grid_kw + result.der_kw == pytest.approx(total_served(result), abs=BALANCE_TOL)


def test_essential_is_served_across_all_tiers_before_any_comfort():
    # T4's essential (small) must be served before T0's comfort, even though T0 outranks T4.
    d = demand(t0=(50, 100), t4=(5, 0))
    result = allocate_cell(d, grid_available=False, der_capacity_kw=55.0)
    t0 = result.dispatch_by_tier[Tier.T0]
    t4 = result.dispatch_by_tier[Tier.T4]
    assert t4.essential_served_kw == 5  # T4 essential fully served
    assert t0.essential_served_kw == 50  # T0 essential fully served
    assert t0.comfort_served_kw == 0  # no capacity left for T0's comfort
    assert t0.comfort_shed_kw == 100


def test_t0_and_t0d_essential_never_shed_while_der_capacity_remains():
    d = demand(t0d=(10, 0), t0=(40, 0), t1=(0, 100))
    result = allocate_cell(d, grid_available=False, der_capacity_kw=70.0)
    assert result.dispatch_by_tier[Tier.T0D].essential_shed_kw == 0
    assert result.dispatch_by_tier[Tier.T0].essential_shed_kw == 0
    assert result.dispatch_by_tier[Tier.T0D].essential_served_kw == 10
    assert result.dispatch_by_tier[Tier.T0].essential_served_kw == 40
    assert result.dispatch_by_tier[Tier.T1].comfort_served_kw == 20  # 70 - 10 - 40 remaining
    assert result.dispatch_by_tier[Tier.T1].comfort_shed_kw == 80


def test_der_capacity_is_never_wasted_when_demand_exceeds_it():
    d = demand(t0d=(10, 0), t0=(40, 0))
    result = allocate_cell(d, grid_available=False, der_capacity_kw=30.0)
    assert total_served(result) == pytest.approx(30.0)
    assert result.dispatch_by_tier[Tier.T0D].essential_served_kw == 10
    assert result.dispatch_by_tier[Tier.T0].essential_served_kw == 20
    assert result.dispatch_by_tier[Tier.T0].essential_shed_kw == 20


def test_allocate_cell_partial_grid_keeps_exempt_tiers_on_grid():
    d = demand(t0=(40, 0), t1=(20, 0), t3=(0, 50), t4=(0, 10))
    result = allocate_cell_partial_grid(d, exempt_tiers=frozenset({Tier.T0, Tier.T1}), der_capacity_kw=0.0)
    assert result.dispatch_by_tier[Tier.T0].essential_shed_kw == 0
    assert result.dispatch_by_tier[Tier.T1].essential_shed_kw == 0
    assert result.dispatch_by_tier[Tier.T0].essential_served_kw == 40
    assert result.dispatch_by_tier[Tier.T1].essential_served_kw == 20
    assert result.dispatch_by_tier[Tier.T3].comfort_shed_kw == 50
    assert result.dispatch_by_tier[Tier.T4].comfort_shed_kw == 10


def test_allocate_cell_partial_grid_preserves_energy_balance():
    d = demand(t0d=(5, 0), t0=(40, 0), t1=(0, 20), t2=(0, 15), t3=(30, 20), t4=(0, 10))
    result = allocate_cell_partial_grid(d, exempt_tiers=frozenset({Tier.T0D, Tier.T0}), der_capacity_kw=25.0)
    for tier in Tier:
        disp = result.dispatch_by_tier[tier]
        assert disp.essential_served_kw + disp.essential_shed_kw == pytest.approx(d[tier].essential_kw)
        assert disp.comfort_served_kw + disp.comfort_shed_kw == pytest.approx(d[tier].comfort_kw)
    assert result.grid_kw + result.der_kw == pytest.approx(total_served(result))


def test_allocate_cell_grid_branch_returns_the_same_tier_key_set_as_der_branch():
    # H2: both branches must return every Tier key, not just the ones present in the input dict.
    partial_demand = {Tier.T0: TierDemand(10.0, 0.0)}  # deliberately missing the other 5 tiers
    grid_result = allocate_cell(partial_demand, grid_available=True, der_capacity_kw=0.0)
    der_result = allocate_cell(partial_demand, grid_available=False, der_capacity_kw=5.0)
    assert set(grid_result.dispatch_by_tier) == set(Tier)
    assert set(der_result.dispatch_by_tier) == set(Tier)
