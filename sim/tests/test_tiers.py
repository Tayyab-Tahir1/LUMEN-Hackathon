from lumen_sim.domain.tiers import SHED_ORDER, Tier


def test_weights_match_spec():
    assert Tier.T0D.weight == 1000
    assert Tier.T0.weight == 1000
    assert Tier.T1.weight == 100
    assert Tier.T2.weight == 10
    assert Tier.T3.weight == 1
    assert Tier.T4.weight == 0.1


def test_sheddable_flags():
    assert Tier.T0D.sheddable is False
    assert Tier.T0.sheddable is False
    assert Tier.T1.sheddable is True
    assert Tier.T2.sheddable is True
    assert Tier.T3.sheddable is True
    assert Tier.T4.sheddable is True


def test_shed_order_sheds_lowest_weight_first():
    assert SHED_ORDER[0] is Tier.T4
    assert SHED_ORDER[-1] in (Tier.T0, Tier.T0D)
    weights = [t.weight for t in SHED_ORDER]
    assert weights == sorted(weights)


def test_shed_order_excludes_nothing_and_has_no_duplicates():
    assert set(SHED_ORDER) == set(Tier)
    assert len(SHED_ORDER) == len(set(SHED_ORDER))


def test_tier_values_are_strings():
    assert Tier.T0D.value == "T0D"
    assert Tier.T4.value == "T4"
