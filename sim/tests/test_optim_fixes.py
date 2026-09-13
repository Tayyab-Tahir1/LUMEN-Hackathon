"""S3-fixes: model robustness (H1-H3, H5, M2, M7), extra toy optima, and API-facing solution rows."""

from __future__ import annotations

import json
import logging

import pytest

from lumen_sim.domain import Tier
from lumen_sim.optim.model import build_model, solve_dispatch
from lumen_sim.optim.problem import EdgeSpec, GensetSpec, LoadSpec, OptimProblem, StorageSpec
from lumen_sim.optim.solver import shift_warm_start

TOL = 1e-4
DT = 0.25


def _flat(value: float, n: int) -> tuple[float, ...]:
    return (float(value),) * n


def _load(cell: str, tier: Tier, essential: tuple[float, ...], comfort: float = 0.0) -> LoadSpec:
    return LoadSpec(cell, tier, tuple(float(v) for v in essential), _flat(comfort, len(essential)))


def _pack(n: int, pid: str = "p", cell: str = "A", **overrides) -> StorageSpec:
    spec = dict(
        id=pid, cell_id=cell, energy_kwh_0=100.0, reserve_kwh=0.0, usable_kwh=_flat(100.0, n),
        p_charge_kw=_flat(0.0, n), p_discharge_kw=_flat(100.0, n), eta_charge=1.0, eta_discharge=1.0,
    )
    spec.update(overrides)
    return StorageSpec(**spec)


def _solve(problem: OptimProblem, **kwargs):
    solution = solve_dispatch(problem, time_limit_s=20.0, mip_gap=0.0, **kwargs)
    assert solution.status == "Optimal", solution.status
    return solution


def test_h1_a_ceiling_falling_faster_than_discharge_can_follow_stays_feasible():
    n = 4
    problem = OptimProblem(
        cells=("A",), n_ticks=n, loads=(_load("A", Tier.T3, _flat(1.0, n)),),
        storages=(_pack(n, usable_kwh=(100.0, 90.0, 80.0, 70.0), p_discharge_kw=_flat(1.0, n)),),
    )
    solution = _solve(problem)

    for t in range(n):
        assert solution.storage_discharge_kw[("p", t)] <= 1.0 + TOL


def test_h2_the_grid_funds_pre_charging_ahead_of_a_forecast_blackout():
    n = 4
    problem = OptimProblem(
        cells=("A",), n_ticks=n, loads=(_load("A", Tier.T0, (0.0, 0.0, 40.0, 40.0)),),
        storages=(_pack(n, energy_kwh_0=0.0, p_charge_kw=_flat(50.0, n), p_discharge_kw=_flat(50.0, n)),),
        energised=(frozenset({"A"}),) * 2 + (frozenset(),) * 2,
    )
    solution = _solve(problem)

    charged_kwh = sum(solution.storage_charge_kw[("p", t)] for t in (0, 1)) * DT
    assert charged_kwh == pytest.approx(20.0, abs=TOL)  # exactly the 2 x 40 kW x 0.25 h ahead
    imported_kw = solution.grid_import_kw[("A", 0)] + solution.grid_import_kw[("A", 1)]
    assert imported_kw == pytest.approx(80.0, abs=TOL)
    assert solution.essential_indicator[("A", Tier.T0, 2)] == 1
    assert solution.essential_indicator[("A", Tier.T0, 3)] == 1


def test_h3_cold_hides_part_of_the_stored_energy_from_extraction():
    n = 8
    problem = OptimProblem(
        cells=("A",), n_ticks=n, loads=(_load("A", Tier.T0, _flat(1000.0, n)),),
        storages=(
            _pack(n, reserve_kwh=20.0, p_discharge_kw=_flat(1000.0, n), extraction_factor=_flat(0.7, n)),
        ),
    )
    solution = _solve(problem)

    delivered_kwh = sum(solution.storage_discharge_kw[("p", t)] for t in range(n)) * DT
    assert delivered_kwh == pytest.approx((100.0 - 20.0) * 0.7, abs=TOL)


def test_a_dark_city_with_no_der_serves_nothing_and_still_solves():
    n = 4
    problem = OptimProblem(
        cells=("A", "B"), n_ticks=n, loads=(_load("A", Tier.T0, _flat(10.0, n), comfort=5.0),),
        edges=(EdgeSpec("A", "B", 100.0, (True,) * n),),
    )
    solution = _solve(problem)

    for t in range(n):
        assert solution.served_essential_kw[("A", Tier.T0, t)] == pytest.approx(0.0, abs=TOL)
        assert solution.served_comfort_kw[("A", Tier.T0, t)] == pytest.approx(0.0, abs=TOL)


def test_an_all_energised_city_is_served_entirely_from_the_grid():
    n = 4
    problem = OptimProblem(
        cells=("A", "B"), n_ticks=n,
        loads=(_load("A", Tier.T0, _flat(10.0, n), comfort=5.0),
               _load("B", Tier.T4, _flat(2.0, n), comfort=8.0)),
        gensets=(GensetSpec("g", "A", 100.0, 0.0, 1000.0),),
        energised=(frozenset({"A", "B"}),) * n,
    )
    solution = _solve(problem)

    for t in range(n):
        assert solution.grid_import_kw[("A", t)] + solution.grid_import_kw[("B", t)] == pytest.approx(
            25.0, abs=TOL
        )
        assert solution.genset_kw[("g", t)] == pytest.approx(0.0, abs=TOL)
        assert solution.served_comfort_kw[("B", Tier.T4, t)] == pytest.approx(8.0, abs=TOL)


def test_a_one_kw_tie_keeps_the_small_t0_load_whole_before_the_larger_t1_load():
    n = 4
    problem = OptimProblem(
        cells=("A", "B"), n_ticks=n,
        loads=(_load("B", Tier.T0, _flat(0.5, n)), _load("B", Tier.T1, _flat(1.0, n))),
        gensets=(GensetSpec("g", "A", 100.0, 0.0, 10_000.0),),
        edges=(EdgeSpec("A", "B", 1.0, (True,) * n),),
    )
    solution = _solve(problem)

    for t in range(n):
        assert solution.essential_indicator[("B", Tier.T0, t)] == 1
        assert solution.served_essential_kw[("B", Tier.T0, t)] == pytest.approx(0.5, abs=TOL)
        assert solution.essential_indicator[("B", Tier.T1, t)] == 0
        assert solution.served_essential_kw[("B", Tier.T1, t)] == pytest.approx(0.5, abs=TOL)


def _two_pack_problem(ids: tuple[str, ...], n: int = 2) -> OptimProblem:
    return OptimProblem(
        cells=("A",), n_ticks=n, loads=(_load("A", Tier.T0, _flat(10.0, n)),),
        storages=tuple(_pack(n, pid=pid) for pid in ids),
    )


def test_h5_storage_variable_names_follow_the_asset_id_not_its_position():
    _, both = build_model(_two_pack_problem(("ev-x", "ev-y")))
    _, only_y = build_model(_two_pack_problem(("ev-y",)))

    assert both.discharge[("ev-y", 0)].name == only_y.discharge[("ev-y", 0)].name
    assert both.discharge[("ev-x", 0)].name != only_y.discharge[("ev-y", 0)].name


def test_h5_ids_that_sanitise_alike_still_get_distinct_variable_names():
    _, variables = build_model(_two_pack_problem(("a-b", "a_b")))
    assert variables.charge[("a-b", 0)].name != variables.charge[("a_b", 0)].name


def test_h5_a_warm_start_from_a_larger_asset_set_is_safe_when_an_asset_drops_out():
    first = _solve(_two_pack_problem(("ev-x", "ev-y")))
    cold = _solve(_two_pack_problem(("ev-y",)))
    warm = _solve(_two_pack_problem(("ev-y",)), warm_start=first.warm_start)

    assert warm.objective == pytest.approx(cold.objective, rel=1e-6)


def test_h5_the_warm_start_is_shifted_one_tick_inside_the_fine_head():
    previous = {"pch_x_0": 1.0, "pch_x_1": 2.0, "pch_x_2": 3.0, "pch_x_3": 4.0, "pch_x_4": 5.0}
    assert shift_warm_start(previous, fine_ticks=3) == {
        "pch_x_0": 2.0, "pch_x_1": 3.0, "pch_x_2": 3.0, "pch_x_3": 4.0, "pch_x_4": 5.0,
    }


def test_m2_no_warm_start_is_materialised_when_it_is_not_wanted():
    solution = _solve(_two_pack_problem(("ev-y",)), collect_warm_start=False)
    assert solution.warm_start == {}


def test_m7_an_opening_energy_below_the_reserve_is_clamped_and_logged(caplog):
    problem = OptimProblem(cells=("A",), n_ticks=1, storages=(_pack(1, energy_kwh_0=5.0, reserve_kwh=20.0),))
    with caplog.at_level(logging.INFO, logger="lumen_sim.optim.model"):
        build_model(problem)
    assert any("reserve" in record.message for record in caplog.records)


def test_p2_solution_records_are_flat_json_rows_without_tuple_keys():
    n = 2
    problem = OptimProblem(
        cells=("A", "B"), n_ticks=n, loads=(_load("A", Tier.T0, _flat(10.0, n), comfort=5.0),),
        gensets=(GensetSpec("g", "B", 100.0, 0.0, 1000.0),),
        edges=(EdgeSpec("A", "B", 100.0, (True,) * n),),
        storages=(_pack(n),),
    )
    rows = _solve(problem).to_records()

    json.dumps(rows)
    served = [row for row in rows if row["series"] == "served_essential_kw"]
    assert served and {"cell_id", "tier", "tick", "kw"} <= set(served[0])
    assert any(
        row["series"] == "edge_flow_kw" and row["from_cell_id"] == "A" and row["to_cell_id"] == "B"
        for row in rows
    )
    assert any(row["series"] == "genset_kw" and row["asset_id"] == "g" for row in rows)
    assert all(not isinstance(value, tuple) for row in rows for value in row.values())
