from lumen_sim.engine.hazards import HazardEvent, RestorationCurve, energised_cells_at_tick

BASE = frozenset({"a", "b", "c", "d"})


def test_before_trigger_all_cells_stay_energised():
    event = HazardEvent(
        trigger_tick=10, affected_cell_ids=frozenset({"a", "b"}),
        curve=RestorationCurve.STEP, restoration_start_tick=20,
    )
    assert energised_cells_at_tick(5, BASE, (event,)) == BASE


def test_step_curve_cuts_then_restores_instantly():
    event = HazardEvent(
        trigger_tick=0, affected_cell_ids=frozenset({"a", "b"}),
        curve=RestorationCurve.STEP, restoration_start_tick=10,
    )
    during = energised_cells_at_tick(5, BASE, (event,))
    after = energised_cells_at_tick(10, BASE, (event,))
    assert during == frozenset({"c", "d"})
    assert after == BASE


def test_linear_curve_restores_progressively():
    event = HazardEvent(
        trigger_tick=0, affected_cell_ids=frozenset({"a", "b", "c", "d"}),
        curve=RestorationCurve.LINEAR, restoration_start_tick=0, restoration_duration_ticks=4,
    )
    at_start = energised_cells_at_tick(0, BASE, (event,))
    at_half = energised_cells_at_tick(2, BASE, (event,))
    at_end = energised_cells_at_tick(4, BASE, (event,))
    assert at_start == frozenset()
    assert len(at_half) == 2
    assert at_end == BASE
    # monotonically non-decreasing restored count over time
    assert len(at_half) >= len(at_start)
    assert len(at_end) >= len(at_half)


def test_staged_curve_restores_district_by_district():
    stage_a = frozenset({"a"})
    stage_b = frozenset({"b", "c"})
    event = HazardEvent(
        trigger_tick=0, affected_cell_ids=frozenset({"a", "b", "c"}),
        curve=RestorationCurve.STAGED, restoration_start_tick=0,
        stages=(stage_a, stage_b), stage_ticks=4,
    )
    before_any_stage = energised_cells_at_tick(0, BASE, (event,))
    after_stage_one = energised_cells_at_tick(4, BASE, (event,))
    after_stage_two = energised_cells_at_tick(8, BASE, (event,))

    assert "d" in before_any_stage  # unaffected cell stays energised throughout
    assert "a" not in before_any_stage
    assert after_stage_one == frozenset({"a", "d"})
    assert after_stage_two == BASE


def test_multiple_events_combine_without_double_restoring_shared_cells():
    event1 = HazardEvent(
        trigger_tick=0, affected_cell_ids=frozenset({"a"}),
        curve=RestorationCurve.STEP, restoration_start_tick=100,
    )
    event2 = HazardEvent(
        trigger_tick=0, affected_cell_ids=frozenset({"a", "b"}),
        curve=RestorationCurve.STEP, restoration_start_tick=5,
    )
    # event1 still holds cell "a" down at tick 5, even though event2 alone would restore it
    result = energised_cells_at_tick(5, BASE, (event1, event2))
    assert "a" not in result
    assert "b" in result
