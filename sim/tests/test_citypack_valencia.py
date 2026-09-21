"""Smoke test for the committed Valencia city pack (docs/briefs/S8-lumen-pilot.md deliverable 2):
loads the pack and runs 16 ticks of the existing `valencia_blackout` preset
(`lumen_sim.scenarios.library`, already generic -- built for this brief but takes any `City`)
under the rule-based `HeuristicFallback` controller. This only proves the pack is structurally
sound enough for the engine to run on -- it is not a claim about realistic Valencia KPIs.
"""

from lumen_sim.data.loaders import load_city
from lumen_sim.domain import Tier
from lumen_sim.engine.stepper import Stepper
from lumen_sim.optim.heuristic import HeuristicFallback
from lumen_sim.scenarios.assets import augment_with_synthetic_assets, build_der_fleet
from lumen_sim.scenarios.library import get_preset

SMOKE_TICKS = 16


def test_valencia_pack_loads_and_is_structurally_sound():
    city = load_city("valencia")
    assert city.id == "valencia"
    assert len(city.districts) > 0
    assert len(city.cells) > 0
    assert len(city.sites) > 0
    assert any(s.tier.value in ("T0", "T0D") for s in city.sites)


def test_valencia_16_tick_blackout_run_completes_with_heuristic_controller():
    city = augment_with_synthetic_assets(load_city("valencia"))
    scenario = get_preset("valencia_blackout").build(city)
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
    # valencia_blackout is a full-city blackout at t=0: even T0/T0-D see a material shortfall
    # immediately (their own backup only covers *some* load, not all of it), unlike Helsinki's
    # cold-snap smoke test where critical tiers survive the whole horizon untouched.
    assert result.survival_hours_by_tier[Tier.T0D] == 0.0
    assert result.survival_hours_by_tier[Tier.T0] == 0.0
    assert result.essential_shed_kwh_by_tier[Tier.T0D] > 0
    assert result.essential_shed_kwh_by_tier[Tier.T0] > 0
