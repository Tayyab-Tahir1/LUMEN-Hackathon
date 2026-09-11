from lumen_sim.domain import Tier
from lumen_sim.engine.scheduler import EXEMPT_TIERS, RotatingScheduler

GROUPS = tuple(f"{g}.{s}" for g in range(1, 7) for s in (1, 2))  # 12 Lviv-style groups


def test_never_more_than_n_groups_off_at_once():
    scheduler = RotatingScheduler(group_ids=GROUPS, n_groups_off=2, block_ticks=8)
    for tick in range(0, 8 * 30, 3):
        assert len(scheduler.groups_off_at_tick(tick)) <= 2


def test_off_group_set_is_constant_within_a_block():
    scheduler = RotatingScheduler(group_ids=GROUPS, n_groups_off=2, block_ticks=8)
    block_start = scheduler.groups_off_at_tick(16)
    for offset in range(8):
        assert scheduler.groups_off_at_tick(16 + offset) == block_start


def test_off_group_set_changes_between_blocks():
    scheduler = RotatingScheduler(group_ids=GROUPS, n_groups_off=2, block_ticks=8)
    assert scheduler.groups_off_at_tick(0) != scheduler.groups_off_at_tick(8)


def test_off_hours_are_equal_across_groups_within_one_slot():
    scheduler = RotatingScheduler(group_ids=GROUPS, n_groups_off=2, block_ticks=8)
    n_blocks = len(GROUPS) * 5  # several full rotation cycles
    off_counts = dict.fromkeys(GROUPS, 0)
    for block in range(n_blocks):
        for group in scheduler.groups_off_at_tick(block * 8):
            off_counts[group] += 1
    assert max(off_counts.values()) - min(off_counts.values()) <= 1


def test_cells_to_shed_maps_groups_to_cells():
    scheduler = RotatingScheduler(group_ids=GROUPS, n_groups_off=2, block_ticks=8)
    off_groups = scheduler.groups_off_at_tick(0)
    cell_group_id = {"c1": next(iter(off_groups)), "c2": "9.9"}
    shed = scheduler.cells_to_shed(0, cell_group_id)
    assert "c1" in shed
    assert "c2" not in shed


def test_exempt_tiers_are_t0d_t0_t1_t2():
    assert EXEMPT_TIERS == {Tier.T0D, Tier.T0, Tier.T1, Tier.T2}


def test_apply_exemptions_keeps_exempt_tiers_and_cuts_the_rest():
    scheduler = RotatingScheduler(group_ids=GROUPS, n_groups_off=2, block_ticks=8)
    demand = {Tier.T0D: 5, Tier.T0: 10, Tier.T1: 20, Tier.T2: 15, Tier.T3: 40, Tier.T4: 8}
    exempt, cut = scheduler.apply_exemptions(demand)
    assert exempt[Tier.T0D] == 5 and exempt[Tier.T0] == 10
    assert exempt[Tier.T1] == 20 and exempt[Tier.T2] == 15
    assert exempt[Tier.T3] == 0 and exempt[Tier.T4] == 0
    assert cut[Tier.T3] == 40 and cut[Tier.T4] == 8
    assert cut[Tier.T0D] == 0 and cut[Tier.T0] == 0
    for tier in Tier:
        assert exempt[tier] + cut[tier] == demand[tier]
