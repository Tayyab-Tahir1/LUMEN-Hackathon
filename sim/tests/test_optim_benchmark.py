"""Solve-time benchmark on the committed Tallinn snapshot (S3 brief, "Benchmark test").

Marked `slow`: it loads the full 119-cell city and solves the real MILP. Deselect with
`pytest -m "not slow"`. The printed table is the source for docs/MODEL.md's benchmark section --
run with `-s` to see it.
"""

from __future__ import annotations

import os
import time

import pytest

from lumen_sim.data.loaders import load_city
from lumen_sim.engine.clock import TICKS_PER_HOUR
from lumen_sim.engine.state import Actions
from lumen_sim.engine.stepper import Stepper
from lumen_sim.optim.model import build_model, solve_dispatch
from lumen_sim.scenarios.assets import (
    TALLINN_AVAILABLE_IMPORT_FRACTION,
    augment_with_synthetic_assets,
    build_der_fleet,
    build_milp_controller,
    citywide_demand_kw,
)
from lumen_sim.scenarios.base import tallinn_coldsnap

SOLVE_BUDGET_S = 2.0
# Timing asserts depend on the machine and its load; they run only when explicitly requested.
STRICT_TIMING = os.environ.get("LUMEN_BENCH_STRICT") == "1"


class _CaptureFirstDarkTick:
    """Stops the run at the first tick where the whole city is de-energised -- the hardest tick
    for the optimiser (every cell is islanded, every asset is in play)."""

    def __init__(self):
        self.captured = None

    def decide(self, state, forecast):
        if self.captured is None and not state.energised_cells:
            self.captured = (state, forecast)
            raise _Stop
        return Actions()


class _Stop(Exception):
    pass


@pytest.fixture(scope="module")
def blackout_tick():
    city = augment_with_synthetic_assets(load_city("tallinn"))
    scenario = tallinn_coldsnap(city)
    coldest_temp_c = min(scenario.weather_series_c)
    fleet = build_der_fleet(city, coldest_temp_c)
    stepper = Stepper(
        city=city,
        hazard_events=scenario.hazard_events,
        weather_by_tick=scenario.weather_series_c,
        start=scenario.start,
        gensets=fleet.gensets,
        ev_clusters=fleet.ev_clusters,
        batteries=fleet.batteries,
        autonomous_backup_ids=frozenset(b.id for b in fleet.batteries),
        grid_import_cap_kw=TALLINN_AVAILABLE_IMPORT_FRACTION
        * citywide_demand_kw(city, coldest_temp_c),
    )
    capture = _CaptureFirstDarkTick()
    with pytest.raises(_Stop):
        stepper.run(capture, n_ticks=len(scenario.weather_series_c))
    return city, scenario, fleet, capture.captured


@pytest.mark.slow
@pytest.mark.parametrize(
    ("horizon_h", "coarse_tick_span", "is_budget_requirement"), [(24, 8, True), (72, 24, False)]
)
def test_full_city_solve_stays_inside_the_two_second_budget(
    blackout_tick, horizon_h, coarse_tick_span, is_budget_requirement, capsys
):
    """The S3 brief's requirement is H = 24 h inside 2 s: that case must converge (status Optimal)
    within the budget. H = 72 h is measured for docs/MODEL.md only -- from a cold start on a loaded
    laptop it can hit the limit with no incumbent, and the controller would then take its logged
    heuristic fallback for that tick -- so it is printed, not asserted."""
    city, scenario, fleet, (state, forecast) = blackout_tick
    controller = build_milp_controller(
        city, fleet, start=scenario.start, horizon_ticks=horizon_h * TICKS_PER_HOUR,
        time_limit_s=SOLVE_BUDGET_S, coarse_tick_span=coarse_tick_span,
    )
    problem = controller.build_problem(state, forecast)
    build_started = time.perf_counter()
    model, _ = build_model(problem)
    build_seconds = time.perf_counter() - build_started
    integers = sum(1 for v in model.variables() if v.cat == "Integer")

    solution = solve_dispatch(
        problem, time_limit_s=SOLVE_BUDGET_S, mip_gap=controller.mip_gap
    )
    solve_seconds = solution.solve_seconds
    search_seconds = solution.search_seconds

    with capsys.disabled():
        print(
            f"\n  H={horizon_h}h: {len(city.cells)} cells, {problem.n_ticks} model ticks, "
            f"{len(model.variables()):,} vars ({integers:,} integer), "
            f"{model.numConstraints():,} rows, model build {build_seconds:.3f} s -> "
            f"HiGHS search {search_seconds:.3f} s, "
            f"wall incl. model translation {solve_seconds:.3f} s, status {solution.status}"
        )

    if is_budget_requirement:
        assert solution.status == "Optimal", solution.status
        if STRICT_TIMING:
            assert search_seconds <= SOLVE_BUDGET_S


@pytest.mark.slow
def test_warm_starting_does_not_make_consecutive_solves_slower(blackout_tick):
    """Consecutive rolling solves reuse the previous incumbent; the second should not be worse."""
    city, scenario, fleet, (state, forecast) = blackout_tick
    controller = build_milp_controller(city, fleet, start=scenario.start)

    controller.decide(state, forecast)
    controller.decide(state, forecast)

    cold, warm = controller.solve_seconds
    assert controller.fallback_count == 0
    if STRICT_TIMING:
        assert warm <= cold * 2.0, f"warm solve {warm:.3f}s vs cold {cold:.3f}s"


@pytest.mark.slow
def test_a_tiny_time_limit_on_the_full_city_takes_the_logged_fallback(blackout_tick):
    """End to end through `primal_solution_status`: a limit too short to find any incumbent on the
    full city must be classified as unusable and routed to the heuristic, not applied."""
    city, scenario, fleet, (state, forecast) = blackout_tick
    controller = build_milp_controller(city, fleet, start=scenario.start, time_limit_s=1e-3)
    actions = controller.decide(state, forecast)

    assert controller.fallback_count == 1
    assert any(kind == "solver_fallback" for kind, _ in actions.alerts)
    assert actions.islanding_mode == "site_local"
