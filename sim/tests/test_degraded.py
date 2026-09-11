from lumen_sim.engine.degraded import DegradedController


def test_stale_cells_hold_last_known_der_capacity_not_new_max():
    controller = DegradedController(scada_lost_cell_ids=frozenset({"stale-1"}))
    decision = controller.decide(
        cell_ids=["stale-1", "healthy-1"],
        previous_forced_off_cells=frozenset({"stale-1"}),
        previous_der_capacity_by_cell={"stale-1": 5.0},
        max_der_capacity_by_cell={"stale-1": 100.0, "healthy-1": 40.0},
    )
    assert decision.der_capacity_by_cell["stale-1"] == 5.0  # not the new max of 100
    assert "stale-1" in decision.forced_off_cells  # last known breaker state held


def test_healthy_cells_get_full_available_der_capacity():
    controller = DegradedController(scada_lost_cell_ids=frozenset({"stale-1"}))
    decision = controller.decide(
        cell_ids=["stale-1", "healthy-1"],
        previous_forced_off_cells=frozenset(),
        previous_der_capacity_by_cell={},
        max_der_capacity_by_cell={"healthy-1": 40.0},
    )
    assert decision.der_capacity_by_cell["healthy-1"] == 40.0


def test_stale_cell_with_no_prior_forced_off_state_stays_not_forced_off():
    controller = DegradedController(scada_lost_cell_ids=frozenset({"stale-1"}))
    decision = controller.decide(
        cell_ids=["stale-1"],
        previous_forced_off_cells=frozenset(),
        previous_der_capacity_by_cell={},
        max_der_capacity_by_cell={"stale-1": 100.0},
    )
    assert "stale-1" not in decision.forced_off_cells
    assert decision.der_capacity_by_cell["stale-1"] == 0.0


def test_decision_reports_which_cells_are_stale():
    controller = DegradedController(scada_lost_cell_ids=frozenset({"stale-1", "stale-2"}))
    decision = controller.decide(
        cell_ids=["stale-1", "stale-2", "healthy-1"],
        previous_forced_off_cells=frozenset(),
        previous_der_capacity_by_cell={},
        max_der_capacity_by_cell={},
    )
    assert decision.stale_cell_ids == frozenset({"stale-1", "stale-2"})
