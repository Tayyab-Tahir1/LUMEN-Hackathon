from lumen_sim.data.synth_loads import TierDemand
from lumen_sim.domain import Tier
from lumen_sim.engine.baselines import LvivGroupsDiesel, TallinnLineRotation, ValenciaGensetsOnly
from lumen_sim.engine.scheduler import RotatingScheduler
from lumen_sim.engine.state import DerState, ForecastWindow, GensetRuntime, SimState

GROUPS = tuple(f"{g}.{s}" for g in range(1, 7) for s in (1, 2))
EMPTY_FORECAST = ForecastWindow(ticks=(), demand_by_cell=(), temperature_c=(), grid_import_cap_kw=())


def _flat_demand(cell_ids, kw_each) -> dict:
    """Every cell demands `kw_each` kW, all in one tier (tier choice doesn't matter to Tallinn's
    rotation -- it sums total_kw across tiers)."""
    return {cid: {Tier.T3: TierDemand(kw_each, 0.0)} for cid in cell_ids}


def make_state(
    tick=0, demand_by_cell=None, energised_cells=frozenset(), der=None, grid_import_cap_kw=None
) -> SimState:
    return SimState(
        tick=tick,
        energised_cells=energised_cells,
        damaged_edges=frozenset(),
        islands=(),
        demand_by_cell=demand_by_cell or {},
        der=der or DerState(),
        grid_import_cap_kw=grid_import_cap_kw,
        weather_now_c=0.0,
    )


def test_tallinn_rotation_cuts_nothing_when_demand_is_within_available_import():
    # C2: no deficit -> no rotation at all (this is the "never rotates" bug's mirror image --
    # the old controller cut population-worth-of-cells unconditionally, even pre-crisis).
    demand = _flat_demand([f"c{i}" for i in range(10)], 1_000.0)  # 10,000 kW total
    controller = TallinnLineRotation(critical_cell_ids=frozenset())
    state = make_state(demand_by_cell=demand, grid_import_cap_kw=20_000.0)
    actions = controller.decide(state, EMPTY_FORECAST)
    assert actions.forced_off_cells == frozenset()


def test_tallinn_rotation_never_cuts_more_than_200mw():
    cell_ids = [f"c{i}" for i in range(30)]
    demand = _flat_demand(cell_ids, 30_000.0)  # 900 MW total, way over any available import
    controller = TallinnLineRotation(critical_cell_ids=frozenset(), max_shed_kw=200_000.0)
    for tick in range(0, 80, 3):
        state = make_state(tick=tick, demand_by_cell=demand, grid_import_cap_kw=0.0)
        actions = controller.decide(state, EMPTY_FORECAST)
        cut_total = sum(30_000.0 for _ in actions.forced_off_cells)
        assert cut_total <= 200_000.0


def test_tallinn_rotation_never_cuts_a_critical_cell():
    cell_ids = [f"c{i}" for i in range(10)]
    demand = _flat_demand(cell_ids, 30_000.0)
    controller = TallinnLineRotation(
        critical_cell_ids=frozenset({"c0", "c1"}), max_shed_kw=200_000.0
    )
    for tick in range(0, 40, 8):
        state = make_state(tick=tick, demand_by_cell=demand, grid_import_cap_kw=0.0)
        actions = controller.decide(state, EMPTY_FORECAST)
        assert "c0" not in actions.forced_off_cells
        assert "c1" not in actions.forced_off_cells


def test_tallinn_rotation_cut_set_is_constant_within_a_2h_block():
    cell_ids = [f"c{i}" for i in range(20)]
    demand = _flat_demand(cell_ids, 10_000.0)
    controller = TallinnLineRotation(critical_cell_ids=frozenset(), block_ticks=8)
    first = controller.decide(
        make_state(tick=16, demand_by_cell=demand, grid_import_cap_kw=50_000.0), EMPTY_FORECAST
    ).forced_off_cells
    for offset in range(8):
        state = make_state(tick=16 + offset, demand_by_cell=demand, grid_import_cap_kw=50_000.0)
        assert controller.decide(state, EMPTY_FORECAST).forced_off_cells == first


def test_tallinn_rotation_cut_set_changes_across_blocks():
    cell_ids = [f"c{i}" for i in range(20)]
    demand = _flat_demand(cell_ids, 10_000.0)  # 200kW total, need to cut ~150kW -> several cells
    controller = TallinnLineRotation(critical_cell_ids=frozenset(), block_ticks=8)
    block0 = controller.decide(
        make_state(tick=0, demand_by_cell=demand, grid_import_cap_kw=50_000.0), EMPTY_FORECAST
    ).forced_off_cells
    block1 = controller.decide(
        make_state(tick=8, demand_by_cell=demand, grid_import_cap_kw=50_000.0), EMPTY_FORECAST
    ).forced_off_cells
    assert block0 != block1


def test_tallinn_rotation_every_cell_is_on_for_at_least_one_block_per_cycle():
    cell_ids = [f"c{i}" for i in range(20)]
    demand = _flat_demand(cell_ids, 10_000.0)
    controller = TallinnLineRotation(critical_cell_ids=frozenset(), block_ticks=8)
    always_off = set(cell_ids)
    for block_index in range(20):  # comfortably more than one full rotation cycle
        state = make_state(tick=block_index * 8, demand_by_cell=demand, grid_import_cap_kw=50_000.0)
        forced_off = controller.decide(state, EMPTY_FORECAST).forced_off_cells
        always_off &= forced_off
    assert always_off == set()


def test_tallinn_rotation_no_cell_off_two_consecutive_blocks_while_alternatives_exist():
    # deficit sized so k <= n/2 -- the sliding-window rotation only guarantees no immediate
    # repeat when the cut set is at most half the eligible pool (see TallinnLineRotation's
    # docstring); a deficit needing more than half the city is out of this simple scheme's scope.
    cell_ids = [f"c{i}" for i in range(20)]
    demand = _flat_demand(cell_ids, 10_000.0)  # 200,000 kW total
    controller = TallinnLineRotation(critical_cell_ids=frozenset(), block_ticks=8)
    previous = frozenset()
    for block_index in range(10):
        state = make_state(tick=block_index * 8, demand_by_cell=demand, grid_import_cap_kw=150_000.0)
        current = controller.decide(state, EMPTY_FORECAST).forced_off_cells
        assert previous & current == frozenset()
        previous = current


def test_tallinn_rotation_deficit_cap_binds_when_deficit_exceeds_200mw():
    cell_ids = [f"c{i}" for i in range(50)]
    demand = _flat_demand(cell_ids, 10_000.0)  # 500 MW total demand
    controller = TallinnLineRotation(critical_cell_ids=frozenset(), max_shed_kw=200_000.0)
    state = make_state(demand_by_cell=demand, grid_import_cap_kw=0.0)
    actions = controller.decide(state, EMPTY_FORECAST)
    cut_total = sum(10_000.0 for _ in actions.forced_off_cells)
    assert cut_total <= 200_000.0


def test_tallinn_rotation_no_deficit_signal_means_no_cuts():
    # grid_import_cap_kw=None (H3: unlimited import) -> no deficit is ever computed.
    demand = _flat_demand([f"c{i}" for i in range(5)], 10_000.0)
    controller = TallinnLineRotation(critical_cell_ids=frozenset())
    state = make_state(demand_by_cell=demand, grid_import_cap_kw=None)
    actions = controller.decide(state, EMPTY_FORECAST)
    assert actions.forced_off_cells == frozenset()


def test_tallinn_rotation_uses_no_der():
    demand = _flat_demand([f"c{i}" for i in range(5)], 10_000.0)
    controller = TallinnLineRotation(critical_cell_ids=frozenset())
    state = make_state(demand_by_cell=demand, grid_import_cap_kw=0.0)
    actions = controller.decide(state, EMPTY_FORECAST)
    assert actions.genset_on == {}
    assert actions.der_setpoints_kw == {}


def test_valencia_requests_hospital_gensets_only_when_their_cell_has_no_grid():
    genset = GensetRuntime(
        id="g1", cell_id="hospital-cell", kw=500.0, fuel_kwh=24_000.0, min_load_frac=0.3, on=False
    )
    controller = ValenciaGensetsOnly(genset_ids=frozenset({"g1"}))
    state = make_state(energised_cells=frozenset(), der=DerState(gensets=(genset,)))
    actions = controller.decide(state, EMPTY_FORECAST)
    assert actions.genset_on == {"g1": True}
    assert actions.forced_off_cells == frozenset()  # no proactive coordination


def test_valencia_genset_idle_when_grid_available():
    genset = GensetRuntime(
        id="g1", cell_id="hospital-cell", kw=500.0, fuel_kwh=24_000.0, min_load_frac=0.3, on=False
    )
    controller = ValenciaGensetsOnly(genset_ids=frozenset({"g1"}))
    state = make_state(energised_cells=frozenset({"hospital-cell"}), der=DerState(gensets=(genset,)))
    actions = controller.decide(state, EMPTY_FORECAST)
    assert actions.genset_on.get("g1", False) is False


def test_valencia_ignores_gensets_outside_its_own_ids():
    genset = GensetRuntime(
        id="resilience-1", cell_id="c1", kw=100.0, fuel_kwh=2_400.0, min_load_frac=0.3, on=False
    )
    controller = ValenciaGensetsOnly(genset_ids=frozenset({"g1"}))  # doesn't own resilience-1
    state = make_state(energised_cells=frozenset(), der=DerState(gensets=(genset,)))
    actions = controller.decide(state, EMPTY_FORECAST)
    assert "resilience-1" not in actions.genset_on


def test_lviv_requests_diesel_hub_gensets_when_forced_off_or_ungrided():
    scheduler = RotatingScheduler(group_ids=GROUPS, n_groups_off=2, block_ticks=8)
    genset = GensetRuntime(
        id="hub-1-genset", cell_id="hub-1", kw=100.0, fuel_kwh=50.0, min_load_frac=0.3, on=False
    )
    controller = LvivGroupsDiesel(
        scheduler=scheduler, cell_group_id={"hub-1": "1.1"}, genset_ids=frozenset({"hub-1-genset"})
    )
    state = make_state(energised_cells=frozenset(), der=DerState(gensets=(genset,)))
    actions = controller.decide(state, EMPTY_FORECAST)
    assert actions.genset_on == {"hub-1-genset": True}
    assert actions.tier_exempt is True


def test_lviv_uses_the_rotating_scheduler_for_group_shedding():
    scheduler = RotatingScheduler(group_ids=GROUPS, n_groups_off=2, block_ticks=8)
    controller = LvivGroupsDiesel(
        scheduler=scheduler, cell_group_id={"c1": "1.1", "c2": "9.9"}, genset_ids=frozenset()
    )
    off_groups_tick0 = scheduler.groups_off_at_tick(0)
    expected = frozenset({cid for cid, g in {"c1": "1.1", "c2": "9.9"}.items() if g in off_groups_tick0})
    actions = controller.decide(make_state(), EMPTY_FORECAST)
    assert actions.forced_off_cells == expected


def test_lviv_uses_no_evs():
    scheduler = RotatingScheduler(group_ids=GROUPS, n_groups_off=2, block_ticks=8)
    genset = GensetRuntime(
        id="hub-1-genset", cell_id="hub-1", kw=100.0, fuel_kwh=10.0, min_load_frac=0.3, on=False
    )
    controller = LvivGroupsDiesel(
        scheduler=scheduler, cell_group_id={}, genset_ids=frozenset({"hub-1-genset"})
    )
    state = make_state(energised_cells=frozenset(), der=DerState(gensets=(genset,)))
    actions = controller.decide(state, EMPTY_FORECAST)
    assert actions.der_setpoints_kw == {}
