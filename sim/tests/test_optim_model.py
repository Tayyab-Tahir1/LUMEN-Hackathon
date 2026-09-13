"""Toy MILP cases with hand-computed optima (S3 brief, "Tests first").

Every case is small enough that the optimum can be written down by hand, so a regression in the
formulation shows up as a specific wrong number rather than "the solver returned something".
"""

from __future__ import annotations

import highspy
import pytest

from lumen_sim.domain import Tier
from lumen_sim.optim.model import solve_dispatch
from lumen_sim.optim.problem import (
    EdgeSpec,
    GensetSpec,
    LoadSpec,
    ObjectiveWeights,
    OptimProblem,
    PVSpec,
    StorageSpec,
)
from lumen_sim.optim.solver import classify_status

TOL = 1e-4
N = 4  # ticks in every toy case
DT = 0.25


def _flat(value: float, n: int = N) -> tuple[float, ...]:
    return tuple(float(value) for _ in range(n))


def _load(cell: str, tier: Tier, essential: float, comfort: float = 0.0) -> LoadSpec:
    return LoadSpec(cell_id=cell, tier=tier, essential_kw=_flat(essential), comfort_kw=_flat(comfort))


def _solve(problem: OptimProblem):
    solution = solve_dispatch(problem, time_limit_s=20.0, mip_gap=0.0)
    assert solution.status == "Optimal", solution.status
    return solution


def test_a_hospital_without_genset_is_served_through_the_edge_from_a_neighbours_genset():
    problem = OptimProblem(
        cells=("A", "B"),
        n_ticks=N,
        loads=(_load("A", Tier.T0, 100.0),),
        gensets=(GensetSpec(id="g-B", cell_id="B", kw=200.0, min_load_frac=0.0, fuel_kwh=10_000.0),),
        edges=(EdgeSpec(a="A", b="B", cap_kw=500.0, usable=(True,) * N),),
    )
    solution = _solve(problem)

    for t in range(N):
        assert solution.served_essential_kw[("A", Tier.T0, t)] == pytest.approx(100.0, abs=TOL)
        assert solution.essential_indicator[("A", Tier.T0, t)] == 1
        assert solution.genset_kw[("g-B", t)] == pytest.approx(100.0, abs=TOL)
        # flow is signed a -> b, so importing into A from B is negative
        assert solution.edge_flow_kw[(("A", "B"), t)] == pytest.approx(-100.0, abs=TOL)


def test_b_reserve_soc_is_never_violated_and_caps_total_discharge():
    problem = OptimProblem(
        cells=("A",),
        n_ticks=N,
        loads=(_load("A", Tier.T0, 100.0),),
        storages=(
            StorageSpec(
                id="ev-A",
                cell_id="A",
                energy_kwh_0=50.0,
                reserve_kwh=40.0,
                usable_kwh=_flat(80.0),
                p_charge_kw=_flat(0.0),
                p_discharge_kw=_flat(100.0),
                eta_charge=1.0,
                eta_discharge=1.0,
            ),
        ),
    )
    solution = _solve(problem)

    for t in range(N):
        assert solution.storage_energy_kwh[("ev-A", t)] >= 40.0 - TOL
    discharged_kwh = sum(solution.storage_discharge_kw[("ev-A", t)] for t in range(N)) * DT
    assert discharged_kwh == pytest.approx(10.0, abs=TOL)


def test_c_t0_essential_is_kept_while_t3_comfort_is_shed_under_a_power_shortage():
    problem = OptimProblem(
        cells=("A",),
        n_ticks=N,
        loads=(_load("A", Tier.T0, 50.0), _load("A", Tier.T3, 0.0, comfort=50.0)),
        storages=(
            StorageSpec(
                id="bat-A",
                cell_id="A",
                energy_kwh_0=1000.0,
                reserve_kwh=0.0,
                usable_kwh=_flat(1000.0),
                p_charge_kw=_flat(0.0),
                p_discharge_kw=_flat(60.0),
                eta_charge=1.0,
                eta_discharge=1.0,
            ),
        ),
    )
    solution = _solve(problem)

    for t in range(N):
        assert solution.served_essential_kw[("A", Tier.T0, t)] == pytest.approx(50.0, abs=TOL)
        assert solution.served_comfort_kw[("A", Tier.T3, t)] == pytest.approx(10.0, abs=TOL)


def test_d_edge_capacity_binds_the_transfer_to_a_hospital():
    problem = OptimProblem(
        cells=("A", "B"),
        n_ticks=N,
        loads=(_load("A", Tier.T0, 100.0),),
        gensets=(GensetSpec(id="g-B", cell_id="B", kw=500.0, min_load_frac=0.0, fuel_kwh=10_000.0),),
        edges=(EdgeSpec(a="A", b="B", cap_kw=30.0, usable=(True,) * N),),
    )
    solution = _solve(problem)

    for t in range(N):
        assert solution.served_essential_kw[("A", Tier.T0, t)] == pytest.approx(30.0, abs=TOL)
        assert solution.essential_indicator[("A", Tier.T0, t)] == 0


def test_e_a_damaged_edge_carries_no_power_at_all():
    problem = OptimProblem(
        cells=("A", "B"),
        n_ticks=N,
        loads=(_load("A", Tier.T0, 100.0),),
        gensets=(GensetSpec(id="g-B", cell_id="B", kw=500.0, min_load_frac=0.0, fuel_kwh=10_000.0),),
        edges=(EdgeSpec(a="A", b="B", cap_kw=500.0, usable=(False,) * N),),
    )
    solution = _solve(problem)

    for t in range(N):
        assert solution.served_essential_kw[("A", Tier.T0, t)] == pytest.approx(0.0, abs=TOL)
        assert solution.edge_flow_kw[(("A", "B"), t)] == pytest.approx(0.0, abs=TOL)


def test_f_grid_import_cap_forces_der_use_while_the_grid_is_up():
    problem = OptimProblem(
        cells=("A",),
        n_ticks=N,
        loads=(_load("A", Tier.T0, 100.0),),
        gensets=(GensetSpec(id="g-A", cell_id="A", kw=100.0, min_load_frac=0.0, fuel_kwh=10_000.0),),
        energised=(frozenset({"A"}),) * N,
        grid_import_cap_kw=_flat(40.0),
    )
    solution = _solve(problem)

    for t in range(N):
        assert solution.grid_import_kw[("A", t)] == pytest.approx(40.0, abs=TOL)
        assert solution.genset_kw[("g-A", t)] == pytest.approx(60.0, abs=TOL)
        assert solution.served_essential_kw[("A", Tier.T0, t)] == pytest.approx(100.0, abs=TOL)


def test_f2_a_de_energised_cell_cannot_import_from_the_grid():
    problem = OptimProblem(
        cells=("A",),
        n_ticks=N,
        loads=(_load("A", Tier.T0, 100.0),),
        energised=(frozenset(),) * N,
        grid_import_cap_kw=_flat(10_000.0),
    )
    solution = _solve(problem)

    for t in range(N):
        assert solution.grid_import_kw[("A", t)] == pytest.approx(0.0, abs=TOL)
        assert solution.served_essential_kw[("A", Tier.T0, t)] == pytest.approx(0.0, abs=TOL)


def test_g_genset_min_load_forces_output_up_to_the_floor_and_spills_the_surplus():
    problem = OptimProblem(
        cells=("A",),
        n_ticks=N,
        loads=(_load("A", Tier.T0, 10.0),),
        gensets=(GensetSpec(id="g-A", cell_id="A", kw=100.0, min_load_frac=0.5, fuel_kwh=10_000.0),),
    )
    solution = _solve(problem)

    for t in range(N):
        assert solution.genset_on[("g-A", t)] is True
        assert solution.genset_kw[("g-A", t)] == pytest.approx(50.0, abs=TOL)
        assert solution.served_essential_kw[("A", Tier.T0, t)] == pytest.approx(10.0, abs=TOL)
        assert solution.spill_kw[("A", t)] == pytest.approx(40.0, abs=TOL)


def test_g2_fuel_budget_caps_total_genset_energy_over_the_horizon():
    problem = OptimProblem(
        cells=("A",),
        n_ticks=N,
        loads=(_load("A", Tier.T0, 100.0),),
        gensets=(GensetSpec(id="g-A", cell_id="A", kw=100.0, min_load_frac=0.0, fuel_kwh=10.0),),
    )
    solution = _solve(problem)

    produced_kwh = sum(solution.genset_kw[("g-A", t)] for t in range(N)) * DT
    assert produced_kwh == pytest.approx(10.0, abs=TOL)


def test_h_charge_and_discharge_are_never_simultaneous_at_the_optimum():
    problem = OptimProblem(
        cells=("A",),
        n_ticks=N,
        loads=(_load("A", Tier.T0, 40.0), _load("A", Tier.T2, 0.0, comfort=40.0)),
        gensets=(GensetSpec(id="g-A", cell_id="A", kw=200.0, min_load_frac=0.0, fuel_kwh=10_000.0),),
        storages=(
            StorageSpec(
                id="ev-A",
                cell_id="A",
                energy_kwh_0=50.0,
                reserve_kwh=10.0,
                usable_kwh=_flat(100.0),
                p_charge_kw=_flat(50.0),
                p_discharge_kw=_flat(50.0),
            ),
        ),
    )
    solution = _solve(problem)

    for t in range(N):
        charge = solution.storage_charge_kw[("ev-A", t)]
        discharge = solution.storage_discharge_kw[("ev-A", t)]
        assert min(charge, discharge) == pytest.approx(0.0, abs=TOL)


def test_i_pv_is_curtailed_when_it_exceeds_what_the_cell_can_use():
    """The genset is present only to form the island (PV inverters are grid-following); it is
    dearer than free PV, so the optimum takes 40 kW of PV and curtails the other 60 kW."""
    problem = OptimProblem(
        cells=("A",),
        n_ticks=N,
        loads=(_load("A", Tier.T0, 40.0),),
        gensets=(GensetSpec(id="g-A", cell_id="A", kw=100.0, min_load_frac=0.0, fuel_kwh=10_000.0),),
        pvs=(PVSpec(id="pv-A", cell_id="A", forecast_kw=_flat(100.0)),),
    )
    solution = _solve(problem)

    for t in range(N):
        assert solution.pv_kw[("pv-A", t)] == pytest.approx(40.0, abs=TOL)
        assert solution.genset_kw[("g-A", t)] == pytest.approx(0.0, abs=TOL)
        assert solution.spill_kw[("A", t)] == pytest.approx(0.0, abs=TOL)


def test_grid_forming_requirement_blocks_a_pv_only_island():
    """PV inverters are grid-following: with no genset or storage in the island, nothing can
    form the island's voltage/frequency reference, so no load may be served off PV alone."""
    problem = OptimProblem(
        cells=("A",),
        n_ticks=N,
        loads=(_load("A", Tier.T0, 40.0),),
        pvs=(PVSpec(id="pv-A", cell_id="A", forecast_kw=_flat(100.0)),),
        weights=ObjectiveWeights(grid_forming_fraction=0.05),
    )
    solution = _solve(problem)

    for t in range(N):
        assert solution.served_essential_kw[("A", Tier.T0, t)] == pytest.approx(0.0, abs=TOL)


def test_departure_soc_constraint_holds_energy_back_for_the_departure_tick():
    problem = OptimProblem(
        cells=("A",),
        n_ticks=N,
        loads=(_load("A", Tier.T0, 100.0),),
        storages=(
            StorageSpec(
                id="ev-A",
                cell_id="A",
                energy_kwh_0=50.0,
                reserve_kwh=0.0,
                usable_kwh=_flat(80.0),
                p_charge_kw=_flat(0.0),
                p_discharge_kw=_flat(100.0),
                eta_charge=1.0,
                eta_discharge=1.0,
                departure_min_kwh={2: 45.0},
            ),
        ),
    )
    solution = _solve(problem)

    # 5 kWh may go before the departure tick (50 -> 45), then a full 100 kW tick (45 -> 20).
    assert solution.storage_energy_kwh[("ev-A", 2)] >= 45.0 - TOL
    discharged_kwh = sum(solution.storage_discharge_kw[("ev-A", t)] for t in range(N)) * DT
    assert discharged_kwh == pytest.approx(30.0, abs=TOL)


@pytest.mark.parametrize(
    ("model_status", "has_incumbent", "expected"),
    [
        (highspy.HighsModelStatus.kOptimal, True, "Optimal"),
        (highspy.HighsModelStatus.kTimeLimit, True, "Feasible"),
        (highspy.HighsModelStatus.kIterationLimit, True, "Feasible"),
        (highspy.HighsModelStatus.kTimeLimit, False, "TimeLimitNoIncumbent"),
        (highspy.HighsModelStatus.kInfeasible, False, "Infeasible"),
    ],
)
def test_a_time_limited_stop_is_never_reported_as_optimal(model_status, has_incumbent, expected):
    """pulp maps HiGHS kTimeLimit to LpStatusOptimal even with no incumbent; the controller must be
    able to tell a converged schedule from a partial one, and from no schedule at all."""
    assert classify_status(model_status, has_incumbent) == expected
