"""Stepper-side import-cap enforcement (S3 follow-up item 3): every controller faces the same cap."""

from __future__ import annotations

import pytest

from lumen_sim.domain import Tier
from lumen_sim.engine.dispatch import CellDispatchResult, TierDispatch
from lumen_sim.engine.import_cap import enforce_import_cap

ALL_TIERS = frozenset(Tier)


def _grid_cell(**by_tier: tuple[float, float]) -> CellDispatchResult:
    dispatch = {t: TierDispatch(0.0, 0.0, 0.0, 0.0) for t in Tier}
    for name, (essential, comfort) in by_tier.items():
        dispatch[Tier[name]] = TierDispatch(essential, 0.0, comfort, 0.0)
    total = sum(d.served_kw for d in dispatch.values())
    return CellDispatchResult(dispatch, grid_kw=total, der_kw=0.0)


def test_nothing_changes_while_grid_draw_is_within_the_cap():
    results = {"a": _grid_cell(T3=(40.0, 10.0))}
    outcome = enforce_import_cap(results, {"a": ALL_TIERS}, cap_kw=100.0)
    assert outcome.shed_kw == 0.0
    assert outcome.results["a"] == results["a"]


def test_an_unlimited_cap_never_sheds():
    results = {"a": _grid_cell(T3=(40.0, 10.0))}
    assert enforce_import_cap(results, {"a": ALL_TIERS}, cap_kw=None).shed_kw == 0.0


def test_shedding_runs_t4_comfort_then_t4_essential_then_t3_comfort_until_the_cap_holds():
    results = {
        "a": _grid_cell(T4=(10.0, 20.0), T3=(30.0, 15.0)),
        "b": _grid_cell(T0=(25.0, 0.0)),
    }  # 100 kW of grid draw
    outcome = enforce_import_cap(results, {"a": ALL_TIERS, "b": ALL_TIERS}, cap_kw=60.0)

    a = outcome.results["a"].dispatch_by_tier
    assert a[Tier.T4].comfort_served_kw == pytest.approx(0.0)
    assert a[Tier.T4].essential_served_kw == pytest.approx(0.0)
    assert a[Tier.T3].comfort_served_kw == pytest.approx(5.0)  # 15 - 10 still needed
    assert a[Tier.T3].essential_served_kw == pytest.approx(30.0)
    assert outcome.results["b"].dispatch_by_tier[Tier.T0].essential_served_kw == pytest.approx(25.0)
    assert outcome.shed_kw == pytest.approx(40.0)
    assert sum(r.grid_kw for r in outcome.results.values()) == pytest.approx(60.0)
    assert a[Tier.T4].comfort_shed_kw == pytest.approx(20.0)


def test_a_layer_is_shed_pro_rata_across_cells():
    results = {"a": _grid_cell(T4=(0.0, 30.0)), "b": _grid_cell(T4=(0.0, 10.0))}
    outcome = enforce_import_cap(results, {"a": ALL_TIERS, "b": ALL_TIERS}, cap_kw=20.0)
    assert outcome.results["a"].dispatch_by_tier[Tier.T4].comfort_served_kw == pytest.approx(15.0)
    assert outcome.results["b"].dispatch_by_tier[Tier.T4].comfort_served_kw == pytest.approx(5.0)


def test_der_served_tiers_of_a_tier_exempt_cell_do_not_count_against_the_cap():
    dispatch = {t: TierDispatch(0.0, 0.0, 0.0, 0.0) for t in Tier}
    dispatch[Tier.T1] = TierDispatch(30.0, 0.0, 0.0, 0.0)  # grid (exempt tier)
    dispatch[Tier.T3] = TierDispatch(50.0, 0.0, 0.0, 0.0)  # DER-served (rotation-cut tier)
    results = {"a": CellDispatchResult(dispatch, grid_kw=30.0, der_kw=50.0)}
    outcome = enforce_import_cap(results, {"a": frozenset({Tier.T1})}, cap_kw=40.0)
    assert outcome.shed_kw == 0.0
