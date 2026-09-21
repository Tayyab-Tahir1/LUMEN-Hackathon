"""A live session's KPIs are the batch path's KPIs, rebuilt from the records (docs/LIVE.md §5)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from lumen_sim.domain import Tier
from lumen_sim.engine.records import TickRecord
from lumen_sim.kpi import compute_kpis
from lumen_sim.plant.kpis import scenario_result_from_records
from lumen_sim.plant.twin import TwinPrior
from lumen_sim.scenarios.assets import build_baselines

START = datetime(2026, 1, 15, 0, 0, tzinfo=UTC)
N_TICKS = 8


@pytest.fixture(scope="module")
def batch():
    twin = TwinPrior.from_scenario(
        "tallinn_coldsnap", start=START, horizon_ticks=N_TICKS + 4, hazard_aware=True
    )
    records: list[TickRecord] = []
    result = twin.stepper.run(
        build_baselines(twin.ctx.city, twin.ctx.fleet)["lviv_groups_diesel"],
        N_TICKS,
        on_tick=records.append,
    )
    return twin, result, records


def rebuilt(batch):
    twin, _, records = batch
    return scenario_result_from_records(
        records,
        ev_clusters=twin.ctx.fleet.ev_clusters,
        batteries=twin.ctx.fleet.batteries,
        gensets=twin.ctx.fleet.gensets,
        n_ticks=N_TICKS,
    )


@pytest.mark.parametrize(
    "field",
    [
        "essential_served_kwh_by_tier",
        "essential_shed_kwh_by_tier",
        "comfort_served_kwh_by_tier",
        "comfort_shed_kwh_by_tier",
        "survival_hours_by_tier",
        "strict_survival_hours_by_tier",
    ],
)
def test_per_tier_totals_match_the_batch_scenario_result(batch, field):
    _, result, _ = batch
    reference = getattr(result, field)
    derived = getattr(rebuilt(batch), field)

    assert set(derived) == set(Tier)
    for tier in Tier:
        assert derived[tier] == pytest.approx(reference[tier], rel=1e-9, abs=1e-6)


@pytest.mark.parametrize(
    "field",
    [
        "max_island_cell_count",
        "ticks_with_active_pooling",
        "battery_discharged_kwh",
        "genset_fuel_kwh_used",
        "import_cap_shed_kwh",
        "ticks_import_cap_enforced",
    ],
)
def test_scalar_totals_match_the_batch_scenario_result(batch, field):
    _, result, _ = batch
    assert getattr(rebuilt(batch), field) == pytest.approx(getattr(result, field), abs=1e-6)


def test_ev_discharge_is_attributed_to_the_same_fleet_types(batch):
    _, result, _ = batch
    derived = rebuilt(batch).ev_discharged_kwh_by_fleet_type

    for fleet_type, kwh in result.ev_discharged_kwh_by_fleet_type.items():
        assert derived[fleet_type] == pytest.approx(kwh, abs=1e-6)


def test_per_asset_production_matches(batch):
    _, result, _ = batch
    derived = rebuilt(batch).produced_kwh_by_asset

    assert set(derived) == set(result.produced_kwh_by_asset)
    for asset_id, kwh in result.produced_kwh_by_asset.items():
        assert derived[asset_id] == pytest.approx(kwh, rel=1e-6, abs=1e-6)


def test_the_rebuilt_result_feeds_compute_kpis_unchanged(batch):
    twin, result, records = batch
    shelter_sites = [s for s in twin.ctx.city.sites if s.kind == "shelter"]
    kwargs = dict(
        city=twin.ctx.city, ticks=records, ev_clusters=twin.ctx.fleet.ev_clusters,
        gensets=twin.ctx.fleet.gensets, batteries=twin.ctx.fleet.batteries,
        shelter_sites=shelter_sites, weather_series_c=twin.ctx.scenario.weather_series_c,
        start=twin.ctx.scenario.start,
    )

    reference = compute_kpis(result=result, **kwargs)
    live = compute_kpis(result=rebuilt(batch), **kwargs)

    assert live["cost_eur"] == pytest.approx(reference["cost_eur"], rel=1e-6)
    assert live["co2_avoided_kg"] == pytest.approx(reference["co2_avoided_kg"], rel=1e-6)
    assert live["resilience_score_by_district"] == reference["resilience_score_by_district"]
