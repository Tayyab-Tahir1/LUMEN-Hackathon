"""Smoke test for the committed Helsinki city pack (docs/briefs/S8-lumen-pilot.md deliverable 2):
loads the pack, augments it with synthetic T0-D assets, builds the DER fleet, and runs 16 ticks of
`tallinn_coldsnap` (a generic cold-snap builder despite its name -- it takes any `City` and derives
every hazard/restoration detail from that city's own districts/cells, see `scenarios/base.py`)
under the rule-based `HeuristicFallback` controller. This only proves the pack is structurally
sound enough for the engine to run on -- it is not a claim about realistic Helsinki KPIs.
"""

from lumen_sim.data.loaders import load_city
from lumen_sim.domain import Tier
from lumen_sim.engine.clock import TICK_HOURS
from lumen_sim.engine.stepper import Stepper
from lumen_sim.optim.heuristic import HeuristicFallback
from lumen_sim.scenarios.assets import augment_with_synthetic_assets, build_der_fleet
from lumen_sim.scenarios.base import tallinn_coldsnap

SMOKE_TICKS = 16
HORIZON_H = SMOKE_TICKS * TICK_HOURS


def test_helsinki_pack_loads_and_is_structurally_sound():
    city = load_city("helsinki")
    assert city.id == "helsinki"
    assert len(city.districts) > 0
    assert len(city.cells) > 0
    assert len(city.sites) > 0
    assert any(s.tier.value in ("T0", "T0D") for s in city.sites)


def test_helsinki_16_tick_coldsnap_run_completes_with_heuristic_controller():
    city = augment_with_synthetic_assets(load_city("helsinki"))
    scenario = tallinn_coldsnap(city)
    fleet = build_der_fleet(city, coldest_temp_c=min(scenario.weather_series_c))

    stepper = Stepper(
        city=city,
        hazard_events=scenario.hazard_events,
        weather_by_tick=scenario.weather_series_c,
        start=scenario.start,
        gensets=fleet.gensets,
        ev_clusters=fleet.ev_clusters,
        batteries=fleet.batteries,
        autonomous_backup_ids=frozenset(b.id for b in fleet.batteries),
        asset_host_site_ids=fleet.host_site_ids,
    )

    result = stepper.run(HeuristicFallback(), n_ticks=SMOKE_TICKS)

    assert result is not None
    assert sum(result.essential_served_kwh_by_tier.values()) > 0
    # A cold snap (not a blackout) with hospital/T0-D backup already in place: the critical tiers
    # should survive the whole smoke horizon with no material essential shortfall.
    assert result.survival_hours_by_tier[Tier.T0D] == HORIZON_H
    assert result.survival_hours_by_tier[Tier.T0] == HORIZON_H
    assert result.essential_shed_kwh_by_tier[Tier.T0D] == 0.0
    assert result.essential_shed_kwh_by_tier[Tier.T0] == 0.0
