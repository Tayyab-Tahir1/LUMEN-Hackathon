"""Survival-hours materiality rule (S3 follow-up item 2)."""

from __future__ import annotations

import pytest

from lumen_sim.engine.kpi import essential_shortfall_is_material


@pytest.mark.parametrize(
    ("shed_kw", "demand_kw", "material"),
    [
        (3.0, 600.0, False),  # a telecom mast inside 1 % of a 600 kW tier
        (7.0, 600.0, True),  # past 1 % (6 kW)
        (4.0, 100.0, False),  # 1 % is only 1 kW, but the 5 kW floor governs
        (6.0, 100.0, True),
        (0.0, 0.0, False),
        (5.0, 0.0, False),  # exactly at the floor is not past it
    ],
)
def test_a_shortfall_counts_only_past_one_percent_of_tier_demand_and_five_kw(shed_kw, demand_kw, material):
    assert essential_shortfall_is_material(shed_kw, demand_kw) is material
