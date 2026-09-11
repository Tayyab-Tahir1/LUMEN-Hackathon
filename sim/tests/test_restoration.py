from lumen_sim.domain import Tier
from lumen_sim.engine.restoration import RestorationSequencer


def test_restoration_order_puts_t0d_and_t0_cells_first():
    cell_tiers = {
        "residential-cell": frozenset({Tier.T3}),
        "hospital-cell": frozenset({Tier.T0}),
        "siren-cell": frozenset({Tier.T0D}),
        "shop-cell": frozenset({Tier.T2}),
    }
    sequencer = RestorationSequencer(recharge_cap_kw=1000.0)
    order = sequencer.restoration_order(cell_tiers)

    assert order.index("hospital-cell") < order.index("residential-cell")
    assert order.index("siren-cell") < order.index("residential-cell")
    assert order.index("hospital-cell") < order.index("shop-cell")


def test_restoration_order_is_deterministic():
    cell_tiers = {"a": frozenset({Tier.T0}), "b": frozenset({Tier.T0D}), "c": frozenset({Tier.T3})}
    sequencer = RestorationSequencer(recharge_cap_kw=1000.0)
    assert sequencer.restoration_order(cell_tiers) == sequencer.restoration_order(cell_tiers)


def test_staggered_recharge_never_exceeds_the_cap():
    sequencer = RestorationSequencer(recharge_cap_kw=100.0)
    requested = {"c1": 60.0, "c2": 60.0, "c3": 60.0}
    granted = sequencer.staggered_recharge_kw(requested, cell_tiers={})
    assert sum(granted.values()) <= 100.0
    assert all(granted[c] <= requested[c] for c in requested)


def test_staggered_recharge_grants_full_request_when_under_cap():
    sequencer = RestorationSequencer(recharge_cap_kw=1000.0)
    requested = {"c1": 60.0, "c2": 60.0}
    granted = sequencer.staggered_recharge_kw(requested, cell_tiers={})
    assert granted == requested


def test_staggered_recharge_prioritises_critical_tier_cells_over_lowest_cell_id():
    # H4: a T0 cell must be granted before a non-critical cell, even if its id sorts later --
    # cell id is only a tie-breaker within the same priority band.
    sequencer = RestorationSequencer(recharge_cap_kw=50.0)
    requested = {"z-cell": 50.0, "a-cell": 50.0}
    cell_tiers = {"z-cell": frozenset({Tier.T0}), "a-cell": frozenset({Tier.T3})}
    granted = sequencer.staggered_recharge_kw(requested, cell_tiers)
    assert granted["z-cell"] == 50.0
    assert granted["a-cell"] == 0.0


def test_staggered_recharge_ties_within_a_tier_band_break_on_cell_id():
    sequencer = RestorationSequencer(recharge_cap_kw=50.0)
    requested = {"z-cell": 50.0, "a-cell": 50.0}
    cell_tiers = {"z-cell": frozenset({Tier.T3}), "a-cell": frozenset({Tier.T3})}
    granted = sequencer.staggered_recharge_kw(requested, cell_tiers)
    assert granted["a-cell"] == 50.0
    assert granted["z-cell"] == 0.0
