"""S9 grid-connected DER dispatch under a binding import cap (docs/briefs/S9-lumen-prevent.md).

Toy MILP cases with hand-computed optima, in the style of `test_optim_model.py`. The city balance
the brief asks for, `sum served - sum DER + sum charging <= cap`, is the per-cell balance summed
under the `import_cap` row; these cases pin that it is met with DER in *energised* cells, and that a
genset running in parallel with a live feeder offsets only its host site's load.

Shared toy: cells A and B, both energised, cap 100 kW, T3 essential 80 kW in A and 60 kW in B
(deficit 40 kW). B hosts a pack: 30 kW discharge, 100 kWh, 20 kWh reserve -- over 4 ticks it can
deliver 30 kW throughout (4 x 30 x 0.25 / 0.95 = 31.6 kWh of the 80 above reserve). A hosts a 50 kW
genset with no minimum load.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from lumen_sim.domain import Tier
from lumen_sim.optim.model import build_model, solve_dispatch
from lumen_sim.optim.problem import GensetSpec, LoadSpec, OptimProblem, StorageSpec

TOL = 1e-4
N = 4
CAP_KW = 100.0


def _flat(value: float, n: int = N) -> tuple[float, ...]:
    return tuple(float(value) for _ in range(n))


def _problem(grid_parallel_max_kw: tuple[float, ...] | None, energised: frozenset[str]) -> OptimProblem:
    return OptimProblem(
        cells=("A", "B"),
        n_ticks=N,
        loads=(
            LoadSpec("A", Tier.T3, _flat(80.0), _flat(0.0)),
            LoadSpec("B", Tier.T3, _flat(60.0), _flat(0.0)),
        ),
        storages=(
            StorageSpec(
                id="pack-B", cell_id="B", energy_kwh_0=100.0, reserve_kwh=20.0,
                usable_kwh=_flat(100.0), p_charge_kw=_flat(30.0), p_discharge_kw=_flat(30.0),
            ),
        ),
        gensets=(
            GensetSpec(
                id="g-A", cell_id="A", kw=50.0, min_load_frac=0.0, fuel_kwh=10_000.0,
                grid_parallel_max_kw=grid_parallel_max_kw,
            ),
        ),
        energised=(energised,) * N,
        grid_import_cap_kw=_flat(CAP_KW),
    )


def _solve(problem: OptimProblem):
    solution = solve_dispatch(problem, time_limit_s=20.0, mip_gap=0.0)
    assert solution.status == "Optimal", solution.status
    return solution


def test_der_in_energised_cells_covers_the_whole_deficit_when_the_genset_is_unbounded():
    # 40 kW short: the pack (0.02/kWh) is cheaper than diesel (0.20/kWh), so it runs flat out at
    # 30 kW and the genset tops up the last 10 kW. Everything is served, import sits on the cap.
    solution = _solve(_problem(None, frozenset({"A", "B"})))

    for t in range(N):
        assert solution.served_essential_kw[("A", Tier.T3, t)] == pytest.approx(80.0, abs=TOL)
        assert solution.served_essential_kw[("B", Tier.T3, t)] == pytest.approx(60.0, abs=TOL)
        assert solution.storage_discharge_kw[("pack-B", t)] == pytest.approx(30.0, abs=TOL)
        assert solution.genset_kw[("g-A", t)] == pytest.approx(10.0, abs=TOL)
        grid = solution.grid_import_kw[("A", t)] + solution.grid_import_kw[("B", t)]
        assert grid == pytest.approx(CAP_KW, abs=TOL)


def test_a_grid_parallel_genset_offsets_only_its_host_site_and_the_rest_is_shed_lowest_value_first():
    # The genset may only offset a 5 kW host site: DER = 30 + 5 = 35 kW against a 40 kW deficit.
    # 5 kW must go unserved. Keeping A whole (indicator worth 80 x 0.25 = 20) beats keeping B whole
    # (60 x 0.25 = 15), so B is served 55 kW. Diesel at 0.20 is below T3 essential's 0.5 credit, so
    # the genset runs at its 5 kW bound.
    solution = _solve(_problem(_flat(5.0), frozenset({"A", "B"})))

    for t in range(N):
        assert solution.genset_kw[("g-A", t)] == pytest.approx(5.0, abs=TOL)
        assert solution.storage_discharge_kw[("pack-B", t)] == pytest.approx(30.0, abs=TOL)
        assert solution.served_essential_kw[("A", Tier.T3, t)] == pytest.approx(80.0, abs=TOL)
        assert solution.served_essential_kw[("B", Tier.T3, t)] == pytest.approx(55.0, abs=TOL)
        assert solution.essential_indicator[("A", Tier.T3, t)] == 1
        assert solution.essential_indicator[("B", Tier.T3, t)] == 0
        grid = solution.grid_import_kw[("A", t)] + solution.grid_import_kw[("B", t)]
        assert grid == pytest.approx(CAP_KW, abs=TOL)


def test_the_city_balance_holds_served_minus_der_plus_charging_is_at_most_the_cap():
    solution = _solve(_problem(_flat(5.0), frozenset({"A", "B"})))

    for t in range(N):
        served = sum(v for (_, _, tick), v in solution.served_essential_kw.items() if tick == t)
        der = solution.genset_kw[("g-A", t)] + solution.storage_discharge_kw[("pack-B", t)]
        charging = solution.storage_charge_kw[("pack-B", t)]
        spill = solution.spill_kw[("A", t)] + solution.spill_kw[("B", t)]
        assert served - der + charging + spill <= CAP_KW + TOL
        assert charging == pytest.approx(0.0, abs=TOL)  # no charging while load is being shed


def test_the_grid_parallel_bound_does_not_apply_to_a_de_energised_cell():
    # A dark, B energised, no tie: A cannot import, so its genset runs at its full 50 kW rating as
    # the island source (serving 50 of A's 80 kW) -- the 5 kW host-site bound is for grid-parallel
    # operation only. The committed genset meets the 5 % grid-forming rule. B imports 60 kW.
    solution = _solve(_problem(_flat(5.0), frozenset({"B"})))

    for t in range(N):
        assert solution.grid_import_kw[("A", t)] == pytest.approx(0.0, abs=TOL)
        assert solution.genset_kw[("g-A", t)] == pytest.approx(50.0, abs=TOL)
        assert solution.served_essential_kw[("A", Tier.T3, t)] == pytest.approx(50.0, abs=TOL)
        assert solution.grid_import_kw[("B", t)] == pytest.approx(60.0, abs=TOL)


def test_a_host_bound_below_the_minimum_load_keeps_the_genset_off_while_grid_parallel():
    # 50 kW genset with a 30 % floor (15 kW) and a 5 kW host site: it cannot run grid-parallel at
    # all, so the pack's 30 kW is all the DER there is and 10 kW is shed (from B, as above).
    problem = _problem(_flat(5.0), frozenset({"A", "B"}))
    problem = replace(problem, gensets=(replace(problem.gensets[0], min_load_frac=0.3),))
    solution = _solve(problem)

    for t in range(N):
        assert solution.genset_kw[("g-A", t)] == pytest.approx(0.0, abs=TOL)
        assert solution.served_essential_kw[("A", Tier.T3, t)] == pytest.approx(80.0, abs=TOL)
        assert solution.served_essential_kw[("B", Tier.T3, t)] == pytest.approx(50.0, abs=TOL)


def test_without_the_bound_the_built_model_is_unchanged():
    # Flag-off parity at the formulation level: `grid_parallel_max_kw=None` adds no row, so the
    # model is exactly the pre-S9 one.
    model, _ = build_model(_problem(None, frozenset({"A", "B"})))
    bounded, _ = build_model(_problem(_flat(5.0), frozenset({"A", "B"})))

    assert not [c.name for c in model.constraints() if c.name.startswith("gpar_")]
    assert len([c.name for c in bounded.constraints() if c.name.startswith("gpar_")]) == N


# --- engine: `tick_dispatch.dispatch_tick` with `Actions.grid_connected_der` -------------------
#
# Cells A and B, both energised, no edges, cap 100 kW. A: T0 essential 30, T4 comfort 50 (80 kW).
# B: T3 essential 40, T4 comfort 20 (60 kW). Demand 140, excess 40 without DER.
# DER: a pack in A offering 25 kW; a genset in B offering 50 kW whose host site draws 10 kW.

_CAP = 100.0


def _engine_inputs():
    from lumen_sim.data.synth_loads import TierDemand
    from lumen_sim.engine.der_sources import DerKind, DerSource
    from lumen_sim.engine.site_local import HostLoad

    demand = {
        "A": {Tier.T0: TierDemand(30.0, 0.0), Tier.T4: TierDemand(0.0, 50.0)},
        "B": {Tier.T3: TierDemand(40.0, 0.0), Tier.T4: TierDemand(0.0, 20.0)},
    }
    sources = (
        DerSource("pack-A", "A", DerKind.storage, 25.0, eta_discharge=0.95),
        DerSource("g-B", "B", DerKind.genset, 50.0),
    )
    host_loads = {"site-B": HostLoad("B", Tier.T3, TierDemand(10.0, 0.0))}
    return demand, sources, host_loads, {"g-B": "site-B"}


def _dispatch(grid_connected_der: bool, sources=None, host_by_asset=None):
    from lumen_sim.engine.state import Actions
    from lumen_sim.engine.tick_dispatch import dispatch_tick

    demand, default_sources, host_loads, default_hosts = _engine_inputs()
    return dispatch_tick(
        all_cell_ids=frozenset({"A", "B"}), edges=(), damaged_edges=frozenset(),
        demand_by_cell=demand, hazard_energised=frozenset({"A", "B"}),
        actions=Actions(islanding_mode="coordinated", grid_connected_der=grid_connected_der),
        sources=default_sources if sources is None else sources, host_loads=host_loads,
        host_by_asset=default_hosts if host_by_asset is None else host_by_asset,
        grid_import_cap_kw=_CAP, tick=0,
    )


def _assert_balanced(dispatch, demand):
    for cell, result in dispatch.results.items():
        served = sum(d.served_kw for d in result.dispatch_by_tier.values())
        assert result.grid_kw >= -TOL and result.der_kw >= -TOL  # no cell exports
        assert result.grid_kw + result.der_kw == pytest.approx(served, abs=TOL)
        for tier, d in result.dispatch_by_tier.items():
            want = demand[cell].get(tier)
            total = 0.0 if want is None else want.essential_kw + want.comfort_kw
            assert d.served_kw + d.shed_kw == pytest.approx(total, abs=TOL)
    assert sum(r.grid_kw for r in dispatch.results.values()) <= _CAP + TOL


def test_flag_off_ignores_der_in_energised_cells():
    dispatch = _dispatch(grid_connected_der=False)

    assert dispatch.produced_by_asset == {}
    assert dispatch.import_cap_shed_kw == pytest.approx(40.0, abs=TOL)
    assert all(r.der_kw == 0.0 for r in dispatch.results.values())


def test_flag_on_der_serves_its_own_cell_and_cuts_the_cap_shed_by_what_it_delivers():
    # Pack 25 kW in A (under A's 80 kW demand) + genset bounded to its 10 kW host = 35 kW of DER.
    # Grid-served demand 140 - 35 = 105, so the cap sheds 5 kW, from T4 comfort pro rata.
    demand, *_ = _engine_inputs()
    dispatch = _dispatch(grid_connected_der=True)

    assert dispatch.produced_by_asset["pack-A"] == pytest.approx(25.0, abs=TOL)
    assert dispatch.produced_by_asset["g-B"] == pytest.approx(10.0, abs=TOL)
    assert dispatch.import_cap_shed_kw == pytest.approx(5.0, abs=TOL)
    assert dispatch.results["A"].der_kw == pytest.approx(25.0, abs=TOL)
    assert dispatch.results["B"].der_kw == pytest.approx(10.0, abs=TOL)
    shed = {
        (cell, tier): d.shed_kw
        for cell, r in dispatch.results.items() for tier, d in r.dispatch_by_tier.items()
    }
    assert shed[("A", Tier.T0)] == pytest.approx(0.0, abs=TOL)
    assert shed[("B", Tier.T3)] == pytest.approx(0.0, abs=TOL)
    assert shed[("A", Tier.T4)] + shed[("B", Tier.T4)] == pytest.approx(5.0, abs=TOL)
    _assert_balanced(dispatch, demand)


def test_an_unhosted_genset_does_not_run_grid_parallel():
    demand, *_ = _engine_inputs()
    dispatch = _dispatch(grid_connected_der=True, host_by_asset={})

    assert "g-B" not in dispatch.produced_by_asset
    assert dispatch.import_cap_shed_kw == pytest.approx(15.0, abs=TOL)
    _assert_balanced(dispatch, demand)


def test_a_pack_never_delivers_more_than_its_own_cells_demand():
    from lumen_sim.engine.der_sources import DerKind, DerSource

    demand, *_ = _engine_inputs()
    big_pack = (DerSource("pack-A", "A", DerKind.storage, 500.0, eta_discharge=0.95),)
    dispatch = _dispatch(grid_connected_der=True, sources=big_pack)

    assert dispatch.produced_by_asset["pack-A"] == pytest.approx(80.0, abs=TOL)
    assert dispatch.results["A"].grid_kw == pytest.approx(0.0, abs=TOL)
    assert dispatch.import_cap_shed_kw == pytest.approx(0.0, abs=TOL)
    _assert_balanced(dispatch, demand)


# --- Stepper: `estlink_import_cap` with the flag on (the preset the brief targets) ------------

ESTLINK_TICKS = 8


@pytest.fixture(scope="module")
def estlink_runs():
    from lumen_sim.api.registry import build_context, build_controller
    from lumen_sim.api.runs import build_stepper

    ctx = build_context("estlink_import_cap")
    lumen = build_controller("lumen_milp", ctx)
    lumen_ticks: list = []
    stepper = build_stepper(ctx, ESTLINK_TICKS)
    lumen_result = stepper.run(lumen, ESTLINK_TICKS, on_tick=lumen_ticks.append)
    baseline_result = build_stepper(ctx, ESTLINK_TICKS).run(
        build_controller("tallinn_line_rotation", ctx), ESTLINK_TICKS
    )
    return ctx, lumen, lumen_ticks, lumen_result, baseline_result, stepper


def test_the_interconnector_presets_turn_the_flag_on_and_the_others_do_not():
    from lumen_sim.api.registry import build_context, build_controller

    assert build_controller("lumen_milp", build_context("estlink_import_cap")).grid_connected_der
    assert build_controller("lumen_milp", build_context("interconnector_loss")).grid_connected_der
    assert not build_controller("lumen_milp", build_context("tallinn_coldsnap")).grid_connected_der


def test_estlink_import_is_held_to_the_cap_and_der_is_actually_dispatched(estlink_runs):
    # grid_import_kw alone is held to the cap by construction (enforce_import_cap); the charging draw
    # is not, so the total the interconnector actually carries is what can fail here.
    ctx, _, ticks, result, _, _ = estlink_runs
    for tick in ticks:
        charging_kw = sum(asset.charged_kw for asset in tick.der)
        assert tick.grid_import_kw + charging_kw <= ctx.grid_import_cap_kw + 1e-6
    assert sum(result.produced_kwh_by_asset.values()) > 0
    assert result.genset_fuel_kwh_used > 0


def test_estlink_packs_never_cross_their_reserve_and_never_charge_while_load_is_shed(estlink_runs):
    ctx, _, ticks, _, _, _ = estlink_runs
    reserve_by_cluster = {c.id: c.reserve_soc_mean for c in ctx.fleet.ev_clusters}
    for tick in ticks:
        for asset in tick.der:
            if asset.kind == "ev_cluster" and asset.soc is not None:
                assert asset.soc >= reserve_by_cluster[asset.asset_id] - 1e-9
            if tick.import_cap_shed_kw > 0:
                assert asset.charged_kw == 0.0


def test_estlink_gensets_never_exceed_their_host_sites_demand(estlink_runs):
    from lumen_sim.data.synth_loads import site_demand_kw

    ctx, _, ticks, _, _, stepper = estlink_runs
    sites = {s.id: s for s in ctx.city.sites}
    hosts = ctx.fleet.host_site_ids
    for tick in ticks:
        for asset in tick.der:
            if asset.kind != "genset" or asset.produced_kw <= 0:
                continue
            site = sites[hosts[asset.asset_id]]
            host = site_demand_kw(
                site, tick.timestamp, tick.temperature_c, ctx.city.id, stepper.activated_shelter_ids
            )
            assert asset.produced_kw <= host.essential_kw + host.comfort_kw + 1e-6


def test_estlink_lumen_sheds_less_essential_load_than_current_practice(estlink_runs):
    _, lumen, _, lumen_result, baseline_result, _ = estlink_runs
    lumen_essential = sum(lumen_result.essential_shed_kwh_by_tier.values())
    baseline_essential = sum(baseline_result.essential_shed_kwh_by_tier.values())
    assert lumen_essential < baseline_essential
    assert lumen.fallback_count == 0


# --- `stepper._charging_setpoints`: no grid charging while the import cap is shedding load -----


def _charging(grid_connected_der: bool, shed_kw: float, setpoints: dict[str, float]):
    from lumen_sim.engine.state import Actions
    from lumen_sim.engine.stepper import _charging_setpoints

    return _charging_setpoints(setpoints, Actions(grid_connected_der=grid_connected_der), shed_kw)


def test_charging_is_dropped_and_discharge_kept_when_the_flag_is_on_and_the_cap_sheds():
    kept = _charging(True, 5.0, {"ev-1": 12.0, "ev-2": -8.0, "bat-1": 0.0})

    assert kept == {"ev-2": -8.0, "bat-1": 0.0}


def test_charging_is_untouched_when_the_cap_holds_or_sheds_only_rounding_noise():
    setpoints = {"ev-1": 12.0, "ev-2": -8.0}

    assert _charging(True, 0.0, setpoints) is setpoints
    assert _charging(True, 1e-12, setpoints) is setpoints


def test_charging_is_the_same_object_with_the_flag_off_even_while_shedding():
    setpoints = {"ev-1": 12.0, "ev-2": -8.0}

    assert _charging(False, 5.0, setpoints) is setpoints
